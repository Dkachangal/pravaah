"""Harmonic 3D Sculpture — Procedural Mathematical Contour & Coordinate Generator.

Turns Gemini-conceived mathematical definitions (arbitrary custom (x,y) Catmull-Rom
splines, Gielis superformulas, Fourier polar harmonics, or parametric XY curves)
into crisp, closed, arc-length-uniform 2D contours + geometric shape fingerprints
so Pair 1 (@loop.smooth) generates infinite non-repeating beautiful shapes with
ZERO hardcoded templates.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np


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


def _closed_catmull_rom(pts: np.ndarray, samples_per_seg: int = 18, alpha: float = 0.5) -> np.ndarray:
    """Centripetal closed Catmull-Rom spline through N >= 3 2D control points."""
    n = len(pts)
    if n < 3:
        return pts
    out = []
    for i in range(n):
        p0 = pts[(i - 1) % n]
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        p3 = pts[(i + 2) % n]

        d01 = max(1e-5, float(np.linalg.norm(p1 - p0))) ** alpha
        d12 = max(1e-5, float(np.linalg.norm(p2 - p1))) ** alpha
        d23 = max(1e-5, float(np.linalg.norm(p3 - p2))) ** alpha

        t0 = 0.0
        t1 = t0 + d01
        t2 = t1 + d12
        t3 = t2 + d23

        ts = np.linspace(t1, t2, samples_per_seg, endpoint=False)
        for t in ts:
            a1 = (t1 - t) / (t1 - t0) * p0 + (t - t0) / (t1 - t0) * p1
            a2 = (t2 - t) / (t2 - t1) * p1 + (t - t1) / (t2 - t1) * p2
            a3 = (t3 - t) / (t3 - t2) * p2 + (t - t2) / (t3 - t2) * p3
            b1 = (t2 - t) / (t2 - t0) * a1 + (t - t0) / (t2 - t0) * a2
            b2 = (t3 - t) / (t3 - t1) * a2 + (t - t1) / (t3 - t1) * a3
            c = (t2 - t) / (t2 - t1) * b1 + (t - t1) / (t2 - t1) * b2
            out.append(c)
    return np.asarray(out, dtype=np.float64)


def _closed_poly_subdivide(pts: np.ndarray, samples_per_seg: int = 16, corner_round: float = 0.22) -> np.ndarray:
    """Chaikin-smoothed closed polygon for crisp yet subtly beveled geometric shapes."""
    cur = np.asarray(pts, dtype=np.float64)
    if corner_round > 0.01:
        r = _clamp(corner_round, 0.05, 0.35)
        for _ in range(2):
            nxt = []
            n = len(cur)
            for i in range(n):
                p0 = cur[i]
                p1 = cur[(i + 1) % n]
                nxt.append((1.0 - r) * p0 + r * p1)
                nxt.append(r * p0 + (1.0 - r) * p1)
            cur = np.asarray(nxt, dtype=np.float64)
    out = []
    n = len(cur)
    for i in range(n):
        p0 = cur[i]
        p1 = cur[(i + 1) % n]
        for k in range(samples_per_seg):
            u = k / float(samples_per_seg)
            out.append((1.0 - u) * p0 + u * p1)
    return np.asarray(out, dtype=np.float64)


def _build_mirror_x_contour(half_pts: list[list[float]]) -> np.ndarray:
    """Build a cleanly ordered closed symmetric loop from right-half (x >= 0) top->bottom points."""
    cleaned: list[tuple[float, float]] = []
    for p in half_pts:
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            x = _num(p[0], 0.0, -5.0, 5.0)
            y = _num(p[1], 0.0, -5.0, 5.0)
            cleaned.append((abs(x), y))
    if len(cleaned) < 3:
        raise ValueError("mirror_x spline requires at least 3 valid [x,y] points")
    right = list(cleaned)
    left = [(-x, y) for (x, y) in reversed(right) if x > 1e-4]
    # Avoid duplicating axis endpoints
    full = right + left
    # Remove near-duplicate consecutive vertices
    dedup = [full[0]]
    for pt in full[1:]:
        if math.hypot(pt[0] - dedup[-1][0], pt[1] - dedup[-1][1]) > 1e-3:
            dedup.append(pt)
    if len(dedup) > 2 and math.hypot(dedup[0][0] - dedup[-1][0], dedup[0][1] - dedup[-1][1]) < 1e-3:
        dedup.pop()
    return np.asarray(dedup, dtype=np.float64)


def _eval_raw_contour(shape_spec: dict[str, Any]) -> np.ndarray:
    """Evaluate a Gemini shape specification into a dense closed 2D curve (M, 2)."""
    mode = str(shape_spec.get("contour_mode") or shape_spec.get("mode") or "polar_harmonic").strip().lower()
    rot_deg = _num(shape_spec.get("rotation_deg", 0.0), 0.0, -360.0, 360.0)
    aspect_x = _num(shape_spec.get("aspect_x", 1.0), 1.0, 0.55, 1.85)
    aspect_y = _num(shape_spec.get("aspect_y", 1.0), 1.0, 0.55, 1.85)

    if mode in ("spline_coords", "custom_coords", "polygon_coords", "coords"):
        raw_pts = shape_spec.get("points") or shape_spec.get("coords") or []
        if not isinstance(raw_pts, list) or len(raw_pts) < 3:
            raise ValueError("spline_coords requires at least 3 [x, y] points")
        mirror_x = bool(shape_spec.get("mirror_x", False))
        if mirror_x:
            ctrl = _build_mirror_x_contour(raw_pts)
        else:
            parsed = []
            for p in raw_pts:
                if isinstance(p, (list, tuple)) and len(p) >= 2:
                    px = _num(p[0], 0.0, -10.0, 10.0)
                    py = _num(p[1], 0.0, -10.0, 10.0)
                    if not parsed or math.hypot(px - parsed[-1][0], py - parsed[-1][1]) > 1e-3:
                        parsed.append((px, py))
            if len(parsed) > 2 and math.hypot(parsed[0][0] - parsed[-1][0], parsed[0][1] - parsed[-1][1]) < 1e-3:
                parsed.pop()
            if len(parsed) < 3:
                raise ValueError("spline_coords collapsed to <3 distinct points")
            ctrl = np.asarray(parsed, dtype=np.float64)
        smooth_mode = str(shape_spec.get("smooth", "spline")).strip().lower()
        if smooth_mode in ("polygon", "sharp", "bevel", "chaikin"):
            roundness = _num(shape_spec.get("corner_round", 0.16), 0.16, 0.0, 0.35)
            curve = _closed_poly_subdivide(ctrl, samples_per_seg=14, corner_round=roundness)
        else:
            curve = _closed_catmull_rom(ctrl, samples_per_seg=18, alpha=0.5)

    elif mode in ("superformula", "gielis"):
        m = _num(shape_spec.get("m", 6.0), 6.0, 2.0, 16.0)
        # Snap m to clean integer or half-integer so the loop always closes seamlessly!
        m = round(m) if abs(m - round(m)) < 0.3 else round(m * 2.0) / 2.0
        n1 = _num(shape_spec.get("n1", 1.2), 1.2, 0.28, 14.0)
        n2 = _num(shape_spec.get("n2", 1.6), 1.6, 0.25, 16.0)
        n3 = _num(shape_spec.get("n3", 1.6), 1.6, 0.25, 16.0)
        a = _num(shape_spec.get("a", 1.0), 1.0, 0.4, 2.2)
        b = _num(shape_spec.get("b", 1.0), 1.0, 0.4, 2.2)
        turns = 2.0 if (m % 1.0) > 0.1 else 1.0
        theta = np.linspace(0.0, 2.0 * math.pi * turns, 720, endpoint=False)
        t1 = np.abs(np.cos(m * theta / 4.0) / a) ** n2
        t2 = np.abs(np.sin(m * theta / 4.0) / b) ** n3
        denom = np.maximum(1e-6, (t1 + t2) ** (1.0 / n1))
        r = np.clip(1.0 / denom, 0.08, 6.0)
        # Optional subtle modulation
        mod_k = int(round(_num(shape_spec.get("mod_k", 0), 0, 0, 12)))
        mod_a = _num(shape_spec.get("mod_amp", 0.0), 0.0, -0.35, 0.35)
        if mod_k > 0 and abs(mod_a) > 1e-4:
            r = r * (1.0 + mod_a * np.cos(mod_k * theta))
        curve = np.stack([r * np.cos(theta), r * np.sin(theta)], axis=1)

    elif mode in ("parametric_xy", "parametric", "lissajous_contour", "epicycloid"):
        theta = np.linspace(0.0, 2.0 * math.pi, 720, endpoint=False)
        x_terms = shape_spec.get("x_terms") or [[1.0, 1, 0.0], [0.22, 3, 0.0]]
        y_terms = shape_spec.get("y_terms") or [[1.0, 1, 0.0], [-0.22, 3, 0.0]]
        x = np.zeros_like(theta)
        y = np.zeros_like(theta)
        for term in x_terms[:8]:
            if isinstance(term, (list, tuple)) and len(term) >= 2:
                amp = _num(term[0], 0.0, -2.5, 2.5)
                freq = int(round(_num(term[1], 1, 1, 12)))
                ph = math.radians(_num(term[2] if len(term) > 2 else 0.0, 0.0, -360.0, 360.0))
                x += amp * np.cos(freq * theta + ph)
        for term in y_terms[:8]:
            if isinstance(term, (list, tuple)) and len(term) >= 2:
                amp = _num(term[0], 0.0, -2.5, 2.5)
                freq = int(round(_num(term[1], 1, 1, 12)))
                ph = math.radians(_num(term[2] if len(term) > 2 else 0.0, 0.0, -360.0, 360.0))
                y += amp * np.sin(freq * theta + ph)
        curve = np.stack([x, y], axis=1)

    else:  # polar_harmonic (Fourier radial harmonics)
        theta = np.linspace(0.0, 2.0 * math.pi, 720, endpoint=False)
        harmonics = shape_spec.get("harmonics") or [[5, 0.24, 0.0], [10, 0.06, 0.0]]
        r = np.ones_like(theta)
        for h in harmonics[:10]:
            if isinstance(h, (list, tuple)) and len(h) >= 2:
                k = int(round(_num(h[0], 3, 1, 16)))
                amp = _num(h[1], 0.15, -0.55, 0.55)
                ph = math.radians(_num(h[2] if len(h) > 2 else 0.0, 0.0, -360.0, 360.0))
                r = r + amp * np.cos(k * theta + ph)
        # Keep strictly positive & well-formed
        r_min = float(np.min(r))
        if r_min < 0.22:
            r = r - r_min + 0.22
        curve = np.stack([r * np.cos(theta), r * np.sin(theta)], axis=1)

    # Optional vertical taper (great for crowns, bells, teardrops, lanterns)
    taper_y = _num(shape_spec.get("taper_y", 0.0), 0.0, -0.45, 0.45)
    if abs(taper_y) > 1e-4:
        yn = curve[:, 1] / max(1e-5, float(np.max(np.abs(curve[:, 1]))))
        curve[:, 0] = curve[:, 0] * (1.0 + taper_y * yn)

    # Apply aspect + rotation
    curve[:, 0] *= aspect_x
    curve[:, 1] *= aspect_y
    if abs(rot_deg) > 1e-3:
        rad = math.radians(rot_deg)
        c, s = math.cos(rad), math.sin(rad)
        rx = curve[:, 0] * c - curve[:, 1] * s
        ry = curve[:, 0] * s + curve[:, 1] * c
        curve = np.stack([rx, ry], axis=1)

    return curve


def normalize_and_validate_contour(shape_spec: dict[str, Any]) -> tuple[np.ndarray, dict[str, Any]]:
    """Evaluate, center, scale to unit radius, validate geometry, and compute shape fingerprint.

    Returns (dense_uniform_curve[512, 2], metrics_dict).
    """
    raw = _eval_raw_contour(shape_spec)
    if raw.ndim != 2 or raw.shape[1] != 2 or len(raw) < 24:
        raise ValueError("Contour evaluation returned insufficient points")
    if not np.isfinite(raw).all():
        raise ValueError("Contour contains NaN or Inf values")

    # Center by bounding-box midpoint blended with centroid for visually balanced framing
    xmin, ymin = float(np.min(raw[:, 0])), float(np.min(raw[:, 1]))
    xmax, ymax = float(np.max(raw[:, 0])), float(np.max(raw[:, 1]))
    w, h = xmax - xmin, ymax - ymin
    if w < 1e-4 or h < 1e-4:
        raise ValueError(f"Degenerate flat contour (w={w:.4f}, h={h:.4f})")

    aspect = max(w / h, h / w)
    if aspect > 2.45:
        raise ValueError(f"Contour aspect ratio too extreme ({aspect:.2f} > 2.45)")

    cx = 0.5 * (xmin + xmax) * 0.65 + float(np.mean(raw[:, 0])) * 0.35
    cy = 0.5 * (ymin + ymax) * 0.65 + float(np.mean(raw[:, 1])) * 0.35
    pts = raw - np.array([cx, cy], dtype=np.float64)

    max_r = float(np.max(np.linalg.norm(pts, axis=1)))
    if max_r < 1e-4:
        raise ValueError("Contour collapsed to origin")
    pts = pts / max_r

    # Resample to 512 uniform arc-length points along closed loop
    dense = resample_closed_uniform(pts, 512)

    # Signed shoelace area check (reject ultra-thin lines or tangled figure-8 cancellations)
    x = dense[:, 0]
    y = dense[:, 1]
    area = 0.5 * abs(float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)))
    perim = float(np.sum(np.linalg.norm(np.roll(dense, -1, axis=0) - dense, axis=1)))
    if perim < 2.2:
        raise ValueError(f"Contour perimeter too short ({perim:.2f})")
    if area < 0.22:
        raise ValueError(f"Contour encloses too little area ({area:.2f}); avoid self-crossing or skinny slits")

    # Rotation-invariant radial Fourier fingerprint (8 harmonics) for geometric anti-repetition
    radii = np.linalg.norm(dense, axis=1)
    fft_mag = np.abs(np.fft.rfft(radii))
    dc = max(1e-6, float(fft_mag[0]))
    fp = [round(float(fft_mag[k] / dc), 3) for k in range(1, 9)]
    # Compactness ratio (4*pi*area / perim^2; 1.0 = perfect circle, lower = more intricate)
    compactness = round(float(4.0 * math.pi * area / max(1e-6, perim * perim)), 3)

    metrics = {
        "area": round(area, 3),
        "perimeter": round(perim, 3),
        "aspect": round(aspect, 3),
        "compactness": compactness,
        "fingerprint": fp,
    }
    return dense, metrics


def resample_closed_uniform(pts: np.ndarray, n_samples: int) -> np.ndarray:
    """Resample a closed 2D loop into `n_samples` exact equal-arc-length points."""
    closed = np.vstack([pts, pts[0:1]])
    diffs = np.diff(closed, axis=0)
    seg_lens = np.linalg.norm(diffs, axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg_lens)])
    total = float(cum[-1])
    if total < 1e-6:
        return np.repeat(pts[0:1], n_samples, axis=0)
    targets = np.linspace(0.0, total, n_samples, endpoint=False)
    xs = np.interp(targets, cum, closed[:, 0])
    ys = np.interp(targets, cum, closed[:, 1])
    return np.stack([xs, ys], axis=1)


def contour_similarity(fp_a: list[float] | None, fp_b: list[float] | None) -> float:
    """Return geometric similarity in [0, 1] between two radial Fourier shape fingerprints."""
    if not fp_a or not fp_b or len(fp_a) != len(fp_b):
        return 0.0
    a = np.asarray(fp_a, dtype=np.float64)
    b = np.asarray(fp_b, dtype=np.float64)
    dist = float(np.linalg.norm(a - b))
    # Two genuinely identical shapes have dist ~0.00; distinct shapes have dist >= 0.08
    return max(0.0, min(1.0, 1.0 - dist / 0.12))


def sample_concentric_layers(
    dense_contour: np.ndarray,
    num_layers: int,
    r_min_frac: float = 0.14,
    r_max_frac: float = 1.0,
    bead_spacing: float = 0.056,
    min_beads_inner: int = 18,
    max_beads_outer: int = 112,
) -> list[dict[str, Any]]:
    """Build `num_layers` nested concentric bead rings from innermost (i=0) to outermost (i=N-1).

    Bead count scales smoothly with each layer's physical perimeter so beads form
    razor-clean, evenly spaced shimmering pearl/gem necklaces at every scale!
    """
    perim_unit = float(np.sum(np.linalg.norm(np.roll(dense_contour, -1, axis=0) - dense_contour, axis=1)))
    layers = []
    for i in range(num_layers):
        u = i / float(max(1, num_layers - 1))
        # Slight power curve gives generous breathing room for inner shapes & majestic outer span
        scale = r_min_frac + (r_max_frac - r_min_frac) * (u ** 1.06)
        layer_perim = perim_unit * scale
        n_beads = int(round(layer_perim / max(0.025, bead_spacing)))
        n_beads = max(min_beads_inner, min(max_beads_outer, n_beads))
        pts = resample_closed_uniform(dense_contour, n_beads) * scale
        layers.append({
            "idx": i,
            "u": u,
            "scale": scale,
            "n_beads": n_beads,
            "pts": pts.astype(np.float32),  # (n_beads, 2)
        })
    return layers
