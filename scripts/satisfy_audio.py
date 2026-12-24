"""Satisfy Lab 48 kHz Stereo Modal & Musical ASMR Audio Synthesizer (Pair 1).

100% procedural collision-driven audio: zero voiceover, zero external audio files.
Supports rich acoustic/tactile materials (marimba, kalimba, glass, crystal, bell, wood,
steel_drum, water_drop, pluck, jelly, bubble, handpan, velvet, bamboo, synth_bell) AND
arbitrary Gemini-authored custom partial tables in spec["audio"]["materials"].
"""
from __future__ import annotations

import math
import wave
from typing import Any

import numpy as np
from scipy.signal import butter, lfilter

try:
    from scripts.satisfy_spec import clamp, midi_to_hz, note_to_midi, num, scale_midi
except ModuleNotFoundError:
    from satisfy_spec import clamp, midi_to_hz, note_to_midi, num, scale_midi

SAMPLE_RATE = 48000

# Each material:
#   parts: list of (freq_ratio, relative_amp, decay_sec)
#   noise: optional (amp, decay_sec, band: "low"|"mid"|"high"|"white")
#   bend:  optional (semitone_shift, decay_sec)  # positive starts high & bends down; negative sweeps up (water/bubble!)
#   wobble: optional (depth_frac, hz)
#   attack: attack time in seconds
#   brightness: 0..1 harmonic velocity sensitivity
MATERIALS: dict[str, dict[str, Any]] = {
    "marimba": {
        "parts": [(1.0, 1.0, 0.34), (4.0, 0.24, 0.085), (10.0, 0.06, 0.025)],
        "noise": (0.14, 0.012, "low"),
        "attack": 0.0025,
    },
    "kalimba": {
        "parts": [(1.0, 1.0, 0.55), (2.92, 0.26, 0.16), (5.85, 0.10, 0.06), (0.5, 0.12, 0.22)],
        "noise": (0.10, 0.008, "mid"),
        "attack": 0.002,
    },
    "handpan": {
        "parts": [(1.0, 1.0, 0.85), (2.0, 0.42, 0.48), (3.0, 0.22, 0.30), (4.02, 0.08, 0.14)],
        "noise": (0.11, 0.016, "low"),
        "wobble": (0.04, 4.5),
        "attack": 0.004,
    },
    "glass": {
        "parts": [(1.0, 1.0, 0.65), (2.32, 0.40, 0.38), (3.86, 0.20, 0.22), (5.43, 0.09, 0.11)],
        "noise": (0.08, 0.006, "high"),
        "attack": 0.0015,
    },
    "crystal": {
        "parts": [(1.0, 1.0, 0.90), (2.003, 0.45, 0.72), (3.01, 0.24, 0.44), (5.12, 0.12, 0.25)],
        "noise": (0.06, 0.005, "high"),
        "wobble": (0.05, 6.2),
        "attack": 0.0015,
    },
    "bell": {
        "parts": [(0.5, 0.32, 1.1), (1.0, 1.0, 0.95), (2.0, 0.45, 0.65), (2.4, 0.28, 0.45), (3.0, 0.20, 0.32), (4.2, 0.10, 0.18)],
        "noise": (0.09, 0.007, "high"),
        "attack": 0.0012,
    },
    "wood": {
        "parts": [(1.0, 1.0, 0.11), (2.58, 0.38, 0.045), (4.7, 0.15, 0.018)],
        "noise": (0.26, 0.014, "mid"),
        "attack": 0.0012,
    },
    "bamboo": {
        "parts": [(1.0, 1.0, 0.17), (2.15, 0.34, 0.075), (3.95, 0.12, 0.030)],
        "noise": (0.20, 0.015, "mid"),
        "bend": (0.6, 0.025),
        "attack": 0.0018,
    },
    "steel_drum": {
        "parts": [(1.0, 1.0, 0.48), (2.0, 0.55, 0.32), (2.98, 0.26, 0.19), (4.05, 0.12, 0.10)],
        "noise": (0.12, 0.010, "mid"),
        "wobble": (0.06, 8.0),
        "attack": 0.0025,
    },
    "water_drop": {
        "parts": [(1.0, 1.0, 0.14), (2.0, 0.14, 0.06)],
        "noise": (0.08, 0.008, "high"),
        "bend": (-7.5, 0.065),
        "attack": 0.002,
    },
    "bubble": {
        "parts": [(1.0, 1.0, 0.11), (1.98, 0.12, 0.05)],
        "noise": (0.06, 0.006, "mid"),
        "bend": (-11.0, 0.055),
        "attack": 0.0015,
    },
    "jelly": {
        "parts": [(1.0, 1.0, 0.22), (1.52, 0.35, 0.12), (2.1, 0.12, 0.07)],
        "noise": (0.16, 0.020, "low"),
        "bend": (3.2, 0.055),
        "wobble": (0.16, 14.0),
        "attack": 0.004,
    },
    "pluck": {
        "parts": [(1.0, 1.0, 0.45), (2.0, 0.52, 0.26), (3.0, 0.28, 0.16), (4.0, 0.16, 0.10), (5.0, 0.09, 0.06)],
        "noise": (0.10, 0.006, "high"),
        "attack": 0.0012,
    },
    "velvet": {
        "parts": [(1.0, 1.0, 0.42), (2.0, 0.20, 0.22), (0.5, 0.28, 0.48)],
        "noise": (0.10, 0.025, "low"),
        "attack": 0.007,
    },
    "synth_bell": {
        "parts": [(1.0, 1.0, 0.58), (2.0, 0.36, 0.36), (3.0, 0.18, 0.24), (4.5, 0.11, 0.14)],
        "noise": (0.05, 0.005, "high"),
        "wobble": (0.04, 5.5),
        "attack": 0.002,
    },
}


def _resolve_material(name: Any, custom_bank: dict[str, Any] | None = None) -> dict[str, Any]:
    bank = custom_bank or {}
    if isinstance(name, dict):
        mat = dict(name)
    else:
        key = str(name or "marimba").strip().lower().replace("-", "_").replace(" ", "_")
        if key in bank and isinstance(bank[key], dict):
            mat = dict(bank[key])
        elif key in MATERIALS:
            mat = dict(MATERIALS[key])
        else:
            # Fuzzy fallback by substring
            matched = next((v for k, v in MATERIALS.items() if k in key or key in k), None)
            mat = dict(matched) if matched else dict(MATERIALS["marimba"])
    if isinstance(mat.get("like"), str):
        base = _resolve_material(mat["like"], None)
        merged = dict(base)
        merged.update({k: v for k, v in mat.items() if k != "like"})
        mat = merged
    if not isinstance(mat.get("parts"), list) or not mat["parts"]:
        mat["parts"] = MATERIALS["marimba"]["parts"]
    return mat


def _band_noise(n: int, band: str, rng: np.random.Generator) -> np.ndarray:
    x = rng.standard_normal(n).astype(np.float64)
    nyq = SAMPLE_RATE * 0.5
    try:
        if band == "low":
            b, a = butter(2, min(900.0 / nyq, 0.95), btype="low")
            x = lfilter(b, a, x)
        elif band == "mid":
            b, a = butter(2, [400.0 / nyq, min(3200.0 / nyq, 0.95)], btype="band")
            x = lfilter(b, a, x)
        elif band == "high":
            b, a = butter(2, min(2800.0 / nyq, 0.95), btype="high")
            x = lfilter(b, a, x)
    except Exception:
        pass
    mx = float(np.max(np.abs(x))) or 1.0
    return x / mx


def synth_hit(
    mat: dict[str, Any],
    f0: float,
    velocity: float,
    decay_mult: float,
    rng: np.random.Generator,
) -> np.ndarray:
    """Synthesize a single tactile/musical modal note with velocity-sensitive harmonics."""
    f0 = clamp(float(f0), 48.0, 5200.0)
    vel = clamp(float(velocity), 0.08, 1.0)
    dmult = clamp(float(decay_mult), 0.25, 3.5)

    parts = []
    max_dec = 0.12
    for p in mat.get("parts") or []:
        if isinstance(p, (list, tuple)) and len(p) >= 3:
            ratio, amp, dec = float(p[0]), float(p[1]), max(0.012, float(p[2]) * dmult)
            if f0 * ratio < SAMPLE_RATE * 0.44 and amp > 1e-4:
                parts.append((ratio, amp, dec))
                if dec > max_dec:
                    max_dec = dec
    if not parts:
        parts = [(1.0, 1.0, 0.30 * dmult)]
        max_dec = 0.30 * dmult

    dur = clamp(max_dec * 4.2, 0.08, 2.2)
    n = max(64, int(round(dur * SAMPLE_RATE)))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE

    # Instantaneous frequency curve (supports pitch bends like water drops / bubbles / jelly!)
    bend = mat.get("bend")
    if isinstance(bend, (list, tuple)) and len(bend) >= 2 and abs(float(bend[0])) > 1e-3:
        semi = clamp(float(bend[0]), -24.0, 24.0)
        b_tau = clamp(float(bend[1]), 0.005, 0.8)
        ratio_curve = 2.0 ** ((semi / 12.0) * np.exp(-t / b_tau))
        phase_base = 2.0 * math.pi * f0 * np.cumsum(ratio_curve) / SAMPLE_RATE
    else:
        phase_base = 2.0 * math.pi * f0 * t

    y = np.zeros(n, dtype=np.float64)
    # Subtle micro-detune per hit makes rapid arpeggios feel organic & lush rather than robotic
    detune = 1.0 + float(rng.uniform(-0.0018, 0.0018))
    for idx, (ratio, amp, dec) in enumerate(parts):
        # Higher partials scale more strongly with impact velocity (natural acoustic physics!)
        vel_scale = vel ** (0.85 + 0.28 * min(idx, 3))
        env = np.exp(-t / dec)
        ph = phase_base * (ratio * detune) + float(rng.uniform(0.0, 2.0 * math.pi))
        y += (amp * vel_scale) * np.sin(ph) * env

    # Optional subtle AM wobble (handpan shimmer / jelly jiggle)
    wob = mat.get("wobble")
    if isinstance(wob, (list, tuple)) and len(wob) >= 2:
        depth = clamp(float(wob[0]), 0.0, 0.45)
        whz = clamp(float(wob[1]), 0.5, 40.0)
        y *= (1.0 - depth * 0.5) + (depth * 0.5) * np.sin(2.0 * math.pi * whz * t)

    # Tactile transient click / mallet thump
    nz = mat.get("noise")
    if isinstance(nz, (list, tuple)) and len(nz) >= 2 and float(nz[0]) > 1e-4:
        n_amp = clamp(float(nz[0]), 0.0, 0.8) * (vel ** 1.15)
        n_dec = clamp(float(nz[1]), 0.002, 0.15)
        band = str(nz[2]).lower() if len(nz) >= 3 else "mid"
        n_len = min(n, max(32, int(round(n_dec * 5.0 * SAMPLE_RATE))))
        nt = np.arange(n_len, dtype=np.float64) / SAMPLE_RATE
        y[:n_len] += n_amp * _band_noise(n_len, band, rng) * np.exp(-nt / n_dec)

    # Smooth attack + end tail taper (zero clicks)
    atk_n = max(8, min(n // 4, int(round(clamp(float(mat.get("attack", 0.002)), 0.0006, 0.04) * SAMPLE_RATE))))
    y[:atk_n] *= np.linspace(0.0, 1.0, atk_n)
    tail_n = min(n // 5, int(0.015 * SAMPLE_RATE))
    if tail_n > 2:
        y[-tail_n:] *= np.linspace(1.0, 0.0, tail_n)

    peak = float(np.max(np.abs(y)))
    if peak > 1e-6:
        y *= (vel / peak) * 0.65
    return y


def _stereo_reverb(st: np.ndarray, amount: float) -> np.ndarray:
    """Lush, zero-metallic stereo reverb via staggered feedback delay lines + damping."""
    amt = clamp(float(amount), 0.0, 0.9)
    if amt < 0.01:
        return st
    n = st.shape[0]
    wet = np.zeros_like(st, dtype=np.float64)
    # Prime-ish stereo tap delays (in seconds) with progressive high-cut feel via multi-tap smoothing
    taps_l = [(0.029, 0.34), (0.053, 0.27), (0.089, 0.21), (0.137, 0.16), (0.211, 0.11), (0.313, 0.07)]
    taps_r = [(0.037, 0.34), (0.067, 0.27), (0.107, 0.21), (0.163, 0.16), (0.239, 0.11), (0.347, 0.07)]
    mono = 0.5 * (st[:, 0] + st[:, 1])
    for d_sec, g in taps_l:
        d = int(round(d_sec * SAMPLE_RATE))
        if d < n:
            wet[d:, 0] += mono[:-d] * g
    for d_sec, g in taps_r:
        d = int(round(d_sec * SAMPLE_RATE))
        if d < n:
            wet[d:, 1] += mono[:-d] * g
    # Warm low-pass on reverb tail so bells/glass never turn harsh
    try:
        b, a = butter(2, 4200.0 / (SAMPLE_RATE * 0.5), btype="low")
        wet[:, 0] = lfilter(b, a, wet[:, 0])
        wet[:, 1] = lfilter(b, a, wet[:, 1])
    except Exception:
        pass
    return st * (1.0 - amt * 0.22) + wet * (amt * 0.85)


def _add_ambient_pad(st: np.ndarray, duration: float, pad_cfg: dict[str, Any], rng: np.random.Generator) -> None:
    if not pad_cfg.get("enabled"):
        return
    vol = clamp(float(pad_cfg.get("volume", 0.10)), 0.0, 0.45)
    if vol < 1e-4:
        return
    n = st.shape[0]
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    scale = str(pad_cfg.get("scale", "pentatonic"))
    root = pad_cfg.get("root", "C3")
    bar_sec = clamp(float(pad_cfg.get("bar_sec", 4.0)), 1.5, 16.0)
    chords = pad_cfg.get("chords")
    if not isinstance(chords, list) or not chords:
        chords = [[0, 2, 4], [3, 5, 7], [4, 6, 8], [0, 2, 4]]

    pad = np.zeros((n, 2), dtype=np.float64)
    n_bars = max(1, int(math.ceil(duration / bar_sec)))
    for bi in range(n_bars):
        t0 = bi * bar_sec
        t1 = min(duration, (bi + 1) * bar_sec + 0.6)
        i0 = int(round(t0 * SAMPLE_RATE))
        i1 = min(n, int(round(t1 * SAMPLE_RATE)))
        if i1 - i0 < 64:
            continue
        seg_t = np.arange(i1 - i0, dtype=np.float64) / SAMPLE_RATE
        env = np.sin(math.pi * np.clip(seg_t / max(0.2, (i1 - i0) / SAMPLE_RATE), 0.0, 1.0)) ** 0.7
        chord = chords[bi % len(chords)]
        if not isinstance(chord, list):
            chord = [0, 2, 4]
        for deg in chord[:4]:
            hz = midi_to_hz(scale_midi(scale, None, root, int(num(deg, 0))))
            hz = clamp(hz, 65.0, 880.0)
            # Detuned stereo pair for dreamy width
            l_wave = np.sin(2.0 * math.pi * (hz * 0.9985) * seg_t) + 0.25 * np.sin(2.0 * math.pi * (hz * 2.0) * seg_t)
            r_wave = np.sin(2.0 * math.pi * (hz * 1.0015) * seg_t) + 0.25 * np.sin(2.0 * math.pi * (hz * 2.0) * seg_t)
            pad[i0:i1, 0] += l_wave * env
            pad[i0:i1, 1] += r_wave * env
    mx = float(np.max(np.abs(pad))) or 1.0
    st += (pad / mx) * vol


def _add_pulse_bass(st: np.ndarray, duration: float, bass_cfg: dict[str, Any], root: Any) -> None:
    if not bass_cfg.get("enabled"):
        return
    vol = clamp(float(bass_cfg.get("volume", 0.14)), 0.0, 0.5)
    pulse = clamp(float(bass_cfg.get("pulse_sec", 0.5)), 0.18, 4.0)
    n = st.shape[0]
    hz = clamp(midi_to_hz(note_to_midi(root, 48) - 12), 45.0, 130.0)
    k = 0
    while True:
        ts = k * pulse
        if ts >= duration - 0.05:
            break
        i0 = int(round(ts * SAMPLE_RATE))
        m_len = min(n - i0, int(round(min(pulse * 0.85, 0.42) * SAMPLE_RATE)))
        if m_len > 32:
            tt = np.arange(m_len, dtype=np.float64) / SAMPLE_RATE
            env = np.exp(-tt / 0.11)
            env[:min(120, m_len)] *= np.linspace(0.0, 1.0, min(120, m_len))
            wave_b = (np.sin(2.0 * math.pi * hz * tt) + 0.22 * np.sin(4.0 * math.pi * hz * tt)) * env * vol
            st[i0:i0 + m_len, 0] += wave_b
            st[i0:i0 + m_len, 1] += wave_b
        k += 1


def synthesize_satisfy_audio(
    spec: dict[str, Any],
    sound_events: list[dict[str, Any]],
    out_wav_path: str,
) -> dict[str, Any]:
    """Render 48 kHz 16-bit stereo WAV directly from physics collision sound_events."""
    duration = float(spec["duration"])
    au = spec["audio"]
    tracks_by_id = {str(t["id"]): t for t in au["tracks"]}
    default_track = au["tracks"][0]
    custom_mats = au.get("materials") or {}
    world_w = max(1.0, float(spec["world"]["w"]))
    rng = np.random.default_rng(int(spec.get("seed", 1)) + 9001)

    n_samples = max(SAMPLE_RATE, int(round(duration * SAMPLE_RATE)))
    st = np.zeros((n_samples, 2), dtype=np.float64)

    # Velocity-prioritized clarity gate: during dense avalanches (e.g. 150+ marbles settling in bins),
    # suppress low-speed floor rattle and keep the 2 cleanest, highest-impact musical strikes per 18ms bin!
    valid_events = [ev for ev in sound_events if 0.0 <= float(ev.get("t", -1.0)) < duration - 0.02]
    density_eps = len(valid_events) / max(1.0, duration)
    vel_floor = 0.25 if density_eps > 45.0 else (0.18 if density_eps > 20.0 else 0.12)
    bins: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for ev in valid_events:
        if float(ev.get("vel", 0.5)) < vel_floor:
            continue
        tid = str(ev.get("track", default_track["id"]))
        b_idx = int(float(ev["t"]) / 0.018)
        bins.setdefault((tid, b_idx), []).append(ev)
    filtered_events: list[dict[str, Any]] = []
    for bucket in bins.values():
        bucket.sort(key=lambda e: -float(e.get("vel", 0.5)))
        filtered_events.extend(bucket[:2])
    filtered_events.sort(key=lambda e: float(e["t"]))

    # Pre-resolve materials per track
    mat_cache: dict[str, dict[str, Any]] = {}
    for tid, tr in tracks_by_id.items():
        mat_cache[tid] = _resolve_material(tr.get("material", "marimba"), custom_mats)

    # Maintain per-track melody cursor
    mel_cursor: dict[str, int] = {}
    rendered_count = 0

    for ev in filtered_events:
        t_ev = float(ev["t"])
        tid = str(ev.get("track", default_track["id"]))
        tr = tracks_by_id.get(tid, default_track)
        mat = mat_cache.get(tid) or _resolve_material(tr.get("material", "marimba"), custom_mats)

        # Resolve pitch in musical scale!
        pitch_mode = str(ev.get("pitch", "melody")).lower()
        octaves = int(tr.get("octaves", 3))
        scale_name = str(tr.get("scale", "pentatonic"))
        custom_scale = tr.get("custom_scale")
        n_steps = len(custom_scale) if custom_scale else len(scale_midi_steps(scale_name))
        max_deg = max(3, octaves * n_steps - 1)

        if ev.get("midi") is not None:
            midi = float(ev["midi"])
        else:
            mel = tr.get("melody") or []
            if pitch_mode == "melody" and mel:
                c = mel_cursor.get(tid, 0)
                deg = int(mel[c % len(mel)])
                mel_cursor[tid] = c + 1
            elif pitch_mode == "ascending":
                c = mel_cursor.get(tid, 0)
                deg = c % (max_deg + 1)
                mel_cursor[tid] = c + 1
            elif pitch_mode == "by_x":
                ux = clamp(float(ev.get("x", world_w * 0.5)) / world_w, 0.0, 1.0)
                deg = int(round(ux * max_deg))
            elif pitch_mode == "by_y":
                uy = clamp(1.0 - float(ev.get("y", 640.0)) / max(1.0, float(spec["world"]["h"])), 0.0, 1.0)
                deg = int(round(uy * max_deg))
            elif pitch_mode == "by_speed":
                us = clamp(float(ev.get("vel", 0.5)), 0.0, 1.0)
                deg = int(round(us * max_deg))
            elif pitch_mode == "by_radius":
                ur = clamp(1.0 - (float(ev.get("radius", 12.0)) - 6.0) / 36.0, 0.0, 1.0)
                deg = int(round(ur * max_deg))
            else:
                c = mel_cursor.get(tid, 0)
                # Pleasant melodic wave instead of harsh random jumps
                deg = int(round((0.5 + 0.5 * math.sin(c * 0.42)) * max_deg))
                mel_cursor[tid] = c + 1
            midi = scale_midi(scale_name, custom_scale, tr.get("root", "C4"), deg, octaves) + 12.0 * float(tr.get("octave_shift", 0))

        hz = midi_to_hz(midi)
        vel = clamp(float(ev.get("vel", 0.65)), 0.14, 1.0)
        note = synth_hit(mat, hz, vel, float(tr.get("decay", 1.0)), rng)
        vol = float(tr.get("volume", 0.8))

        # Stereo panning
        pan_mode = str(tr.get("pan", "by_x")).lower()
        if pan_mode == "center":
            pan = 0.0
        elif pan_mode == "spread":
            pan = float(rng.uniform(-0.65, 0.65))
        else:
            pan = clamp((float(ev.get("x", world_w * 0.5)) / world_w) * 2.0 - 1.0, -0.82, 0.82)
        g_l = math.cos((pan + 1.0) * math.pi * 0.25) * vol
        g_r = math.sin((pan + 1.0) * math.pi * 0.25) * vol

        i0 = int(round(t_ev * SAMPLE_RATE))
        m_len = min(len(note), n_samples - i0)
        if m_len > 0:
            st[i0:i0 + m_len, 0] += note[:m_len] * g_l
            st[i0:i0 + m_len, 1] += note[:m_len] * g_r
            rendered_count += 1

    # Optional harmonic chord finale sting for memorable resolution
    if au.get("end_sting") and duration > 6.0:
        tr = default_track
        mat = mat_cache.get(str(tr["id"])) or _resolve_material(tr.get("material", "marimba"), custom_mats)
        sting_t = max(0.5, duration - max(1.1, float(spec["ending"]["fade"]) + 0.45))
        for j, deg in enumerate((0, 2, 4, 5)):
            t_note = sting_t + j * 0.055
            i0 = int(round(t_note * SAMPLE_RATE))
            hz = midi_to_hz(scale_midi(str(tr.get("scale", "pentatonic")), tr.get("custom_scale"), tr.get("root", "C4"), deg))
            note = synth_hit(mat, hz, 0.55, 1.4, rng)
            m_len = min(len(note), n_samples - i0)
            if m_len > 0:
                st[i0:i0 + m_len, 0] += note[:m_len] * 0.45
                st[i0:i0 + m_len, 1] += note[:m_len] * 0.45

    _add_ambient_pad(st, duration, au.get("pad") or {}, rng)
    _add_pulse_bass(st, duration, au.get("bass") or {}, default_track.get("root", "C4"))

    # Lush stereo reverb
    st = _stereo_reverb(st, float(au.get("reverb", 0.25)))

    # Smooth swell-in and seamless end fade (matches video ending fade)
    if au.get("swell"):
        sw = min(n_samples // 10, int(0.18 * SAMPLE_RATE))
        st[:sw] *= np.linspace(0.0, 1.0, sw)[:, None]
    fade_sec = clamp(float(spec["ending"]["fade"]), 0.08, 2.2)
    fd = min(n_samples // 4, int(round(fade_sec * SAMPLE_RATE)))
    if fd > 16:
        st[-fd:] *= np.linspace(1.0, 0.0, fd)[:, None]

    # Gentle soft-clip mastering + peak normalization (-1.0 dBFS, clean & punchy on phones)
    rms = float(np.sqrt(np.mean(st * st))) or 1e-6
    target_drive = min(2.2, 0.18 / max(rms, 1e-5))
    st = np.tanh(st * target_drive * float(au.get("master", 0.9)))
    peak = float(np.max(np.abs(st))) or 1e-6
    st = st * (0.89 / peak)

    pcm = np.clip(st * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(out_wav_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())

    return {
        "wav_path": out_wav_path,
        "duration_sec": round(duration, 2),
        "sample_rate": SAMPLE_RATE,
        "rendered_notes": rendered_count,
        "input_events": len(sound_events),
    }


def scale_midi_steps(scale_name: str) -> list[int]:
    try:
        from scripts.satisfy_spec import SCALES
    except ModuleNotFoundError:
        from satisfy_spec import SCALES
    return SCALES.get(str(scale_name or "pentatonic").lower(), SCALES["pentatonic"])
