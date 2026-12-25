"""Harmonic 3D Sculpture Self-Learning DNA Engine (Pair 1 — @loop.smooth).

Joins Pair 1 store_room records (which carry measured mathematical shape, pedestal,
background, color palette, bead finish, wave mode & velvety audio `dna` tags)
against real YouTube Shorts and Instagram Reels performance to discover what drives
viewer attention, rank winning color schemes & sounds, prevent repeating shapes
(by both name AND geometric radial-Fourier fingerprint), and guide Pravaah's
autonomous Explore / Exploit self-upgrade loop.
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

try:
    from scripts.harmonic_shapes import contour_similarity
except ModuleNotFoundError:
    try:
        from harmonic_shapes import contour_similarity
    except ModuleNotFoundError:
        def contour_similarity(fp_a: Any, fp_b: Any) -> float:  # type: ignore
            return 0.0

KEY_DNA_ATTRS = (
    "archetype",
    "contour_mode",
    "layout",          # 3D pedestal style (marble_disc, obsidian_mirror, liquid_ripple_pool, etc.)
    "bg_style",        # 3D atmospheric background style
    "motion",          # wave_mode (classic_pendulum, reverse_pendulum, butterfly_v_wave, spiral_twist_wave)
    "ball_style",      # bead_finish (ceramic_gloss, metallic_pearl, crystal_gem, velvet_neon)
    "sound_material",  # velvety melodic instrument
    "scale",           # musical scale
    "palette_family",  # color scheme (explicitly tracked for winning-view color selection!)
    "finale_order",
    "layer_count",
    "duration_bucket",
)


def _extract_ids(rec: dict[str, Any]) -> tuple[str, str]:
    plats = rec.get("platforms") if isinstance(rec.get("platforms"), dict) else {}
    yt_p = plats.get("youtube") if isinstance(plats.get("youtube"), dict) else {}
    ig_p = plats.get("instagram") if isinstance(plats.get("instagram"), dict) else {}
    yt_id = str(rec.get("yt_video_id") or rec.get("youtube_video_id") or yt_p.get("youtube_video_id") or yt_p.get("video_id") or "").strip()
    ig_id = str(rec.get("ig_media_id") or ig_p.get("media_id") or ig_p.get("ig_media_id") or ig_p.get("id") or "").strip()
    return yt_id, ig_id


def _norm_title(s: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


def dna_signature(dna: dict[str, Any] | None) -> str:
    if not isinstance(dna, dict) or not dna:
        return ""
    parts = []
    for k in ("archetype", "contour_mode", "layout", "bg_style", "motion", "palette_family", "sound_material"):
        v = str(dna.get(k) or "").strip().lower()
        if v:
            parts.append(f"{k}={v}")
    return "|".join(parts)


def dna_too_similar(a: dict[str, Any] | None, b: dict[str, Any] | None) -> tuple[bool, str]:
    """Return (is_similar, reason). Prevents recycling any shape, CLI signature, or near-identical combo."""
    if not isinstance(a, dict) or not isinstance(b, dict) or not a or not b:
        return False, ""
    va_sig = str(a.get("vc_signature") or "").strip().lower()
    vb_sig = str(b.get("vc_signature") or "").strip().lower()
    if va_sig and vb_sig and va_sig == vb_sig:
        return True, f"identical vc_signature"
    sa = str(a.get("shape_spec") or "").strip().lower()
    sb = str(b.get("shape_spec") or "").strip().lower()
    if sa and sb and sa == sb and sa != "random":
        return True, f"same shape_spec '{sa}'"
    aa = str(a.get("shape_name") or a.get("archetype") or "").strip().lower()
    bb = str(b.get("shape_name") or b.get("archetype") or "").strip().lower()
    if aa and bb and aa == bb:
        return True, f"same shape '{aa}'"
    # Geometric radial-Fourier shape similarity check
    fp_a = a.get("shape_fingerprint")
    fp_b = b.get("shape_fingerprint")
    if isinstance(fp_a, list) and isinstance(fp_b, list) and len(fp_a) == len(fp_b) and fp_a:
        sim = contour_similarity(fp_a, fp_b)
        if sim >= 0.84:
            return True, f"geometric silhouette overlap ({sim:.2f})"
    compare_keys = ("layout", "bg_style", "motion", "ball_style", "palette_family", "contour_mode")
    shared = []
    for k in compare_keys:
        va = str(a.get(k) or "").strip().lower()
        vb = str(b.get(k) or "").strip().lower()
        if va and vb and va == vb:
            shared.append(f"{k}={va}")
    if len(shared) >= 4:
        return True, f"{len(shared)} identical visual/stage attributes ({', '.join(shared[:4])})"
    return False, ""


def compute_dna_lift(
    store_room_pair1: list[dict[str, Any]] | None,
    yt_videos_compact: list[dict[str, Any]] | None,
    ig_media: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Join DNA-tagged Pair 1 Harmonic Sculpture videos with YT + IG analytics and compute per-attribute lift."""
    yt_by_id: dict[str, dict[str, Any]] = {}
    yt_by_title: dict[str, dict[str, Any]] = {}
    for v in yt_videos_compact or []:
        if not isinstance(v, dict):
            continue
        vid = str(v.get("id") or v.get("video_id") or "").strip()
        if vid:
            yt_by_id[vid] = v
        nt = _norm_title(v.get("title"))
        if nt:
            yt_by_title[nt] = v

    ig_by_id: dict[str, dict[str, Any]] = {}
    for m in ig_media or []:
        if not isinstance(m, dict):
            continue
        mid = str(m.get("id") or m.get("media_id") or "").strip()
        if mid:
            ig_by_id[mid] = m

    joined: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for rec in store_room_pair1 or []:
        if not isinstance(rec, dict):
            continue
        dna = rec.get("dna")
        if not isinstance(dna, dict) or not dna:
            continue
        yt_id, ig_id = _extract_ids(rec)
        yt_row = yt_by_id.get(yt_id) if yt_id else None
        if yt_row is None:
            for tfield in (rec.get("yt_title"), rec.get("concept_title")):
                nt = _norm_title(tfield)
                if nt and nt in yt_by_title:
                    yt_row = yt_by_title[nt]
                    break
        ig_row = ig_by_id.get(ig_id) if ig_id else None
        if yt_row is None and ig_row is None:
            continue

        dedup_k = yt_id or ig_id or str(rec.get("video_id") or rec.get("prompt_id") or "")
        if dedup_k in seen_keys:
            continue
        seen_keys.add(dedup_k)

        yt_views = float((yt_row or {}).get("views") or 0)
        ig_views = float((ig_row or {}).get("views") or (ig_row or {}).get("plays") or 0)
        total_views = yt_views + ig_views
        avp = float((yt_row or {}).get("avg_view_percentage") or (yt_row or {}).get("avp") or 0)
        ig_watch = float((ig_row or {}).get("avg_watch_time_sec") or 0)
        likes = float((yt_row or {}).get("likes") or 0) + float((ig_row or {}).get("likes") or 0)
        comments = float((yt_row or {}).get("comments") or 0) + float((ig_row or {}).get("comments") or 0)

        joined.append({
            "video_id": str(rec.get("video_id") or rec.get("prompt_id") or ""),
            "title": str(rec.get("yt_title") or rec.get("concept_title") or "")[:72],
            "yt_views": int(yt_views),
            "ig_views": int(ig_views),
            "total_views": int(total_views),
            "avp": round(avp, 1),
            "ig_watch_sec": round(ig_watch, 2),
            "eng_rate": round(((likes + comments * 3.0) / max(1.0, total_views)) * 100.0, 2),
            "driver_tested": str(rec.get("driver_tested") or "")[:120],
            "dna": dna,
        })

    n_tagged = len(joined)
    if n_tagged == 0:
        return {
            "n_tagged": 0,
            "channel_mean_views": 0.0,
            "attributes": {},
            "top": [],
            "bottom": [],
            "best_combos": [],
            "top_palettes": [],
        }

    mean_views = sum(j["total_views"] for j in joined) / float(n_tagged)
    denom = max(1.0, mean_views)

    attr_buckets: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    combo_buckets: dict[str, list[float]] = defaultdict(list)
    for j in joined:
        dna = j["dna"]
        tv = float(j["total_views"])
        for k in KEY_DNA_ATTRS:
            val = str(dna.get(k) or "").strip().lower()
            if val:
                attr_buckets[k][val].append(tv)
        pal = str(dna.get("palette_family") or "").strip().lower()
        base = str(dna.get("layout") or "").strip().lower()
        snd = str(dna.get("sound_material") or "").strip().lower()
        if pal and base:
            combo_buckets[f"{pal}+{base}+{snd}"].append(tv)

    attributes: dict[str, dict[str, dict[str, Any]]] = {}
    for k, val_map in attr_buckets.items():
        ranked = {}
        for val, arr in sorted(val_map.items(), key=lambda kv: -(sum(kv[1]) / len(kv[1]))):
            mv = sum(arr) / float(len(arr))
            ranked[val] = {
                "n": len(arr),
                "mean_views": round(mv, 1),
                "lift": round(mv / denom, 2),
            }
        attributes[k] = ranked

    top_palettes = [
        {"palette": pk, **pv}
        for pk, pv in list((attributes.get("palette_family") or {}).items())[:5]
    ]
    best_combos = [
        {"combo": ck, "n": len(arr), "mean_views": round(sum(arr) / len(arr), 1), "lift": round((sum(arr) / len(arr)) / denom, 2)}
        for ck, arr in sorted(combo_buckets.items(), key=lambda kv: -(sum(kv[1]) / len(kv[1])))[:6]
    ]

    sorted_vids = sorted(joined, key=lambda x: -x["total_views"])
    return {
        "n_tagged": n_tagged,
        "channel_mean_views": round(mean_views, 1),
        "attributes": attributes,
        "top": sorted_vids[:4],
        "bottom": sorted_vids[-3:] if n_tagged >= 4 else [],
        "best_combos": best_combos,
        "top_palettes": top_palettes,
    }


def explore_exploit_mode(lift: dict[str, Any] | None) -> tuple[str, str]:
    n = int((lift or {}).get("n_tagged") or 0)
    if n < 6:
        return (
            "explore",
            f"EXPLORE MODE ({n}/6 Harmonic Sculpture videos measured): Test wildly diverse mathematical contours (custom splines, superformulas, polar harmonics), personalized 3D pedestals, studio backgrounds, winning color palettes & velvety melodic instruments to discover breakout viral winners fast!",
        )
    if n < 14:
        return (
            "mixed",
            f"BALANCED LEARN MODE ({n} Harmonic Sculpture videos measured): Build ~50% using our highest-view color palettes, pedestals & melodic sounds (lift >= 1.2x) paired with brand-new never-seen shapes, and ~50% bold fresh visual/acoustic experiments!",
        )
    return (
        "exploit",
        f"EXPLOIT + MUTATE MODE ({n} Harmonic Sculpture videos measured): Dedicate ~70% to proven high-view color schemes, bases & soothing instruments (always with brand-new never-repeated mathematical shapes!) and ~30% to fresh wildcard aesthetics!",
    )


def format_lift_for_prompt(lift: dict[str, Any] | None, max_chars: int = 1600) -> str:
    if not isinstance(lift, dict) or not lift.get("n_tagged"):
        return (
            "FRESH START (0 Harmonic 3D Sculpture videos published yet): "
            "Draw initial color inspiration from proven viral high-contrast palettes across our channel history "
            "(luminous molten gold/ruby, synthwave magenta/electric cyan, emerald jade/pearl, royal sapphire/ice gold, sunset coral/amber) "
            "paired with custom complementary dark/marble 3D pedestals — and explore widely diverse mathematical shapes!"
        )
    mode, guidance = explore_exploit_mode(lift)
    lines = [
        f"HARMONIC SCULPTURE DNA PERFORMANCE ({lift['n_tagged']} published videos, mean={lift['channel_mean_views']} combined YT+IG views) | MODE={mode.upper()}:",
        guidance,
    ]
    top_pals = lift.get("top_palettes") or []
    if top_pals:
        lines.append("HIGHEST-SCORING COLOR PALETTES: " + ", ".join(f"{p['palette']} ({p['lift']}x, avg {p['mean_views']}v)" for p in top_pals[:4]))
    top = lift.get("top") or []
    if top:
        lines.append("TOP WINNERS:")
        for v in top[:3]:
            d = v.get("dna") or {}
            lines.append(
                f"  + {v['title']} -> YT {v['yt_views']}v (AVP {v['avp']}%), IG {v['ig_views']}v | "
                f"shape={d.get('archetype')}, palette={d.get('palette_family')}, base={d.get('layout')}, bg={d.get('bg_style')}, sound={d.get('sound_material')}/{d.get('scale')}"
            )
    bot = lift.get("bottom") or []
    if bot:
        lines.append("LOWEST PERFORMERS (avoid repeating these visual/stage combos):")
        for v in bot[:2]:
            d = v.get("dna") or {}
            lines.append(
                f"  - {v['title']} -> YT {v['yt_views']}v, IG {v['ig_views']}v | "
                f"shape={d.get('archetype')}, palette={d.get('palette_family')}, base={d.get('layout')}, sound={d.get('sound_material')}"
            )
    attrs = lift.get("attributes") or {}
    highlights = []
    for k in ("palette_family", "layout", "bg_style", "sound_material", "ball_style", "motion", "contour_mode"):
        vm = attrs.get(k) or {}
        if len(vm) >= 2:
            best_k, best_v = next(iter(vm.items()))
            worst_k, worst_v = list(vm.items())[-1]
            highlights.append(f"{k}: best={best_k} ({best_v['lift']}x, n={best_v['n']}) vs low={worst_k} ({worst_v['lift']}x)")
    if highlights:
        lines.append("ATTRIBUTE LIFTS: " + " | ".join(highlights))
    return "\n".join(lines)[:max_chars]
