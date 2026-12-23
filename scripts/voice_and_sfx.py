#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pravaah Pair 1 Arm: Neural Voice Studio + Millisecond Word Aligner + 48 kHz Cinema Sound Designer.
- Uses 100% free Microsoft Neural Voices via `edge-tts` with exact WordBoundary timestamps
- Maps Gemini-authored `script_beats` to true spoken start/end seconds (ZERO hardcoded durations!)
- Synthesizes bespoke 48 kHz stereo atmospheric music beds + beat-synced cinema Foley SFX
  (whoosh, sub_drop/boom, riser, tick, chime, heartbeat) with smooth sidechain voice ducking
- Masters final stereo audio to broadcast -14 LUFS via FFmpeg loudnorm
"""
import asyncio
import math
import os
import re
import subprocess
import wave
from typing import Any

import numpy as np
from scipy.signal import butter, filtfilt

SAMPLE_RATE = 48000

CURATED_VOICES: dict[str, dict[str, str]] = {
    "andrew": {
        "voice": "en-US-AndrewMultilingualNeural",
        "tone": "warm, hypnotic, editorial male storyteller (ideal for dark psychology & human behavior)",
        "default_rate": "+4%",
        "default_pitch": "-2Hz",
    },
    "brian": {
        "voice": "en-US-BrianMultilingualNeural",
        "tone": "deep, calm, authoritative male documentary narrator (ideal for deep insights & revelations)",
        "default_rate": "+2%",
        "default_pitch": "-3Hz",
    },
    "christopher": {
        "voice": "en-US-ChristopherNeural",
        "tone": "noir, intense, razor-sharp male voice (ideal for manipulation defense & game theory)",
        "default_rate": "+3%",
        "default_pitch": "-3Hz",
    },
    "steffan": {
        "voice": "en-US-SteffanNeural",
        "tone": "crisp, fast-paced investigative male narrator (ideal for live brain tests & perception hacks)",
        "default_rate": "+6%",
        "default_pitch": "-1Hz",
    },
    "ava": {
        "voice": "en-US-AvaMultilingualNeural",
        "tone": "velvet, intelligent, magnetic female narrator (ideal for social dynamics & emotional truths)",
        "default_rate": "+3%",
        "default_pitch": "-1Hz",
    },
    "emma": {
        "voice": "en-US-EmmaMultilingualNeural",
        "tone": "calm, intimate, late-night reflective female voice (ideal for inner psychology & self-awareness)",
        "default_rate": "+1%",
        "default_pitch": "-2Hz",
    },
    "ryan": {
        "voice": "en-GB-RyanNeural",
        "tone": "sharp British documentary authority (ideal for cognitive biases & paradoxes)",
        "default_rate": "+4%",
        "default_pitch": "-2Hz",
    },
    "william": {
        "voice": "en-AU-WilliamNeural",
        "tone": "punchy, charismatic storyteller (ideal for high-energy mind hacks & challenges)",
        "default_rate": "+6%",
        "default_pitch": "-1Hz",
    },
}

VOICE_FALLBACK_ORDER = [
    "en-US-AndrewMultilingualNeural",
    "en-US-BrianMultilingualNeural",
    "en-US-AvaMultilingualNeural",
    "en-GB-RyanNeural",
    "en-US-ChristopherNeural",
]

AUDIO_MOOD_CHORDS: dict[str, dict[str, Any]] = {
    "dark_cinematic": {
        "chords": [(55.0, 82.41, 130.81, 164.81), (43.65, 65.41, 110.0, 164.81), (49.0, 73.42, 123.47, 146.83), (41.2, 61.74, 110.0, 146.83)],
        "pulse_hz": 1.0,
        "cutoff": 560.0,
        "bed_gain": 0.24,
    },
    "hypnotic_pulse": {
        "chords": [(65.41, 98.0, 155.56, 196.0), (58.27, 87.31, 138.59, 174.61), (51.91, 77.78, 123.47, 155.56), (49.0, 73.42, 116.54, 146.83)],
        "pulse_hz": 1.5,
        "cutoff": 680.0,
        "bed_gain": 0.23,
    },
    "tension_thriller": {
        "chords": [(46.25, 69.3, 110.0, 138.59), (49.0, 73.42, 116.54, 146.83), (43.65, 65.41, 103.83, 130.81), (41.2, 61.74, 98.0, 123.47)],
        "pulse_hz": 2.0,
        "cutoff": 480.0,
        "bed_gain": 0.25,
    },
    "warm_reflective": {
        "chords": [(65.41, 98.0, 164.81, 246.94), (55.0, 82.41, 130.81, 196.0), (58.27, 87.31, 146.83, 220.0), (49.0, 73.42, 123.47, 196.0)],
        "pulse_hz": 0.75,
        "cutoff": 760.0,
        "bed_gain": 0.22,
    },
    "neon_mystery": {
        "chords": [(61.74, 92.5, 146.83, 220.0), (55.0, 82.41, 130.81, 196.0), (49.0, 73.42, 123.47, 185.0), (55.0, 82.41, 146.83, 220.0)],
        "pulse_hz": 1.25,
        "cutoff": 640.0,
        "bed_gain": 0.23,
    },
    "focus_tick": {
        "chords": [(55.0, 110.0, 164.81, 220.0), (55.0, 98.0, 146.83, 196.0), (49.0, 98.0, 146.83, 220.0), (55.0, 110.0, 164.81, 246.94)],
        "pulse_hz": 2.0,
        "cutoff": 520.0,
        "bed_gain": 0.19,
    },
}


def resolve_voice_config(voice_hint: str = "", rate_override: str = "", pitch_override: str = "") -> tuple[str, str, str]:
    hint = str(voice_hint or "").strip()
    key = hint.lower()
    if key in CURATED_VOICES:
        cfg = CURATED_VOICES[key]
        return cfg["voice"], rate_override or cfg["default_rate"], pitch_override or cfg["default_pitch"]
    if "Neural" in hint and "-" in hint:
        return hint, rate_override or "+3%", pitch_override or "-2Hz"
    for k, cfg in CURATED_VOICES.items():
        if k in key:
            return cfg["voice"], rate_override or cfg["default_rate"], pitch_override or cfg["default_pitch"]
    cfg = CURATED_VOICES["andrew"]
    return cfg["voice"], rate_override or cfg["default_rate"], pitch_override or cfg["default_pitch"]


def _clean_spoken_text(text: str) -> str:
    s = str(text or "")
    s = re.sub(r"\[[^\]]{1,40}\]", " ", s)
    s = re.sub(r"\*+", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _norm_token(tok: str) -> str:
    return re.sub(r"[^a-z0-9']+", "", str(tok or "").lower())


async def _synthesize_edge_tts_async(text: str, voice: str, rate: str, pitch: str, mp3_path: str) -> list[dict[str, Any]]:
    import edge_tts

    comm = edge_tts.Communicate(
        text=text,
        voice=voice,
        rate=rate,
        pitch=pitch,
        boundary="WordBoundary",
    )
    words: list[dict[str, Any]] = []
    audio_chunks = bytearray()
    async for chunk in comm.stream():
        ctype = chunk.get("type")
        if ctype == "audio":
            audio_chunks.extend(chunk["data"])
        elif ctype == "WordBoundary":
            wtxt = str(chunk.get("text") or "").strip()
            if wtxt:
                start = float(chunk.get("offset", 0)) / 1e7
                dur = float(chunk.get("duration", 0)) / 1e7
                words.append({
                    "word": wtxt,
                    "start": round(start, 4),
                    "end": round(max(start + 0.04, start + dur), 4),
                })

    if len(audio_chunks) < 2048:
        raise RuntimeError(f"edge-tts returned tiny/empty audio ({len(audio_chunks)} bytes) for voice={voice}")

    with open(mp3_path, "wb") as f:
        f.write(audio_chunks)
    return words


def _decode_to_mono_f32(media_path: str, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    wav_tmp = f"{media_path}.48k.wav"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", media_path,
            "-ac", "1", "-ar", str(sample_rate),
            "-c:a", "pcm_s16le", wav_tmp,
        ],
        check=True,
    )
    with wave.open(wav_tmp, "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    try:
        os.remove(wav_tmp)
    except OSError:
        pass
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return arr


def _trim_silence_bounds(mono: np.ndarray, sample_rate: int = SAMPLE_RATE) -> tuple[float, float]:
    if mono.size < 100:
        return 0.0, float(mono.size) / float(sample_rate)
    abs_m = np.abs(mono)
    thresh = max(0.008, float(np.max(abs_m)) * 0.025)
    nz = np.where(abs_m > thresh)[0]
    if nz.size == 0:
        return 0.0, float(mono.size) / float(sample_rate)
    s = max(0.0, (int(nz[0]) / float(sample_rate)) - 0.04)
    e = min(float(mono.size) / float(sample_rate), (int(nz[-1]) / float(sample_rate)) + 0.14)
    return s, max(s + 1.0, e)


def _align_beats_to_words(script_beats: list[dict[str, Any]], words: list[dict[str, Any]], total_voice_dur: float) -> list[dict[str, Any]]:
    """Maps each Gemini script beat to its exact spoken start_sec and end_sec using WordBoundary timestamps."""
    aligned: list[dict[str, Any]] = []
    n_words = len(words)
    cursor = 0
    for idx, beat in enumerate(script_beats):
        spoken = _clean_spoken_text(beat.get("spoken") or beat.get("text") or "")
        beat_tokens = [_norm_token(t) for t in spoken.split() if _norm_token(t)]
        t_count = max(1, len(beat_tokens))
        start_idx = cursor
        if n_words > 0 and cursor < n_words:
            # Advance cursor by matching token length with small alignment window
            target_end = min(n_words, cursor + t_count)
            # Fine-tune boundary by checking last token match within +/- 2 words
            if beat_tokens and target_end < n_words:
                last_tok = beat_tokens[-1]
                for delta in (0, 1, -1, 2, -2):
                    cand = target_end - 1 + delta
                    if start_idx <= cand < n_words and _norm_token(words[cand]["word"]) == last_tok:
                        target_end = cand + 1
                        break
            if idx == len(script_beats) - 1:
                target_end = n_words
            end_idx = max(start_idx + 1, min(n_words, target_end))
            b_start = float(words[start_idx]["start"]) if idx > 0 else 0.0
            b_end = float(words[end_idx - 1]["end"])
            cursor = end_idx
        else:
            frac0 = idx / max(1, len(script_beats))
            frac1 = (idx + 1) / max(1, len(script_beats))
            b_start = frac0 * total_voice_dur
            b_end = frac1 * total_voice_dur

        aligned.append({
            "index": idx,
            "id": str(beat.get("id") or f"beat_{idx+1}"),
            "spoken": spoken,
            "visual_cue": str(beat.get("visual_cue") or beat.get("visual") or ""),
            "sfx": str(beat.get("sfx") or ("whoosh" if idx > 0 else "sub_drop")).lower(),
            "emphasis_words": [str(w).strip() for w in (beat.get("emphasis_words") or []) if str(w).strip()],
            "mood": str(beat.get("mood") or ""),
            "start_sec": round(b_start, 3),
            "end_sec": round(b_end, 3),
        })

    # Make beats strictly contiguous with zero gaps across [0, total_voice_dur]
    for i in range(len(aligned)):
        if i == 0:
            aligned[i]["start_sec"] = 0.0
        else:
            aligned[i]["start_sec"] = aligned[i - 1]["end_sec"]
        if i < len(aligned) - 1:
            next_s = aligned[i + 1]["start_sec"]
            if next_s > aligned[i]["end_sec"]:
                aligned[i]["end_sec"] = round((aligned[i]["end_sec"] + next_s) * 0.5, 3)
            elif aligned[i]["end_sec"] <= aligned[i]["start_sec"] + 0.25:
                aligned[i]["end_sec"] = round(aligned[i]["start_sec"] + 0.5, 3)
        else:
            aligned[i]["end_sec"] = round(max(aligned[i]["start_sec"] + 0.5, total_voice_dur), 3)
    return aligned


def synthesize_voiceover(
    script_beats: list[dict[str, Any]],
    out_voice_mp3: str,
    voice_hint: str = "andrew",
    rate: str = "",
    pitch: str = "",
    tail_pad_sec: float = 0.40,
) -> dict[str, Any]:
    """
    Synthesizes full episode narration with Microsoft Neural TTS (`edge-tts`),
    extracts exact WordBoundary timestamps, and aligns every script beat.
    """
    cleaned_beats = []
    for idx, b in enumerate(script_beats or []):
        if isinstance(b, str):
            b = {"id": f"beat_{idx+1}", "spoken": b}
        sp = _clean_spoken_text(b.get("spoken") or b.get("text") or "")
        if sp:
            cleaned_beats.append({**b, "spoken": sp})

    if not cleaned_beats:
        raise ValueError("No spoken script_beats provided to synthesize_voiceover.")

    full_script = " ".join(b["spoken"] for b in cleaned_beats)
    voice_name, v_rate, v_pitch = resolve_voice_config(voice_hint, rate, pitch)

    candidates = [voice_name] + [v for v in VOICE_FALLBACK_ORDER if v != voice_name]
    last_err = None
    words: list[dict[str, Any]] = []
    used_voice = voice_name

    for cand in candidates[:4]:
        for attempt in range(2):
            try:
                words = asyncio.run(
                    asyncio.wait_for(
                        _synthesize_edge_tts_async(full_script, cand, v_rate, v_pitch, out_voice_mp3),
                        timeout=45.0,
                    )
                )
                used_voice = cand
                last_err = None
                break
            except Exception as exc:
                last_err = exc
                print(f"[VoiceStudio] edge-tts attempt {attempt+1} failed for {cand}: {exc}", flush=True)
        if last_err is None:
            break

    if last_err is not None:
        raise RuntimeError(f"All edge-tts neural voice attempts failed: {last_err}")

    mono = _decode_to_mono_f32(out_voice_mp3, SAMPLE_RATE)
    lead_sec, end_sec = _trim_silence_bounds(mono, SAMPLE_RATE)

    # Shift timestamps cleanly so narration starts right at t = 0.05s (instant scroll-stop audio!)
    lead_shift = max(0.0, lead_sec - 0.05)
    start_sample = int(round(lead_shift * SAMPLE_RATE))
    trimmed = mono[start_sample:] if start_sample < mono.size else mono
    raw_dur = float(trimmed.size) / float(SAMPLE_RATE)
    duration_sec = round(max(12.0, min(55.0, (end_sec - lead_shift) + tail_pad_sec)), 3)

    shifted_words = []
    for w in words:
        ws = max(0.0, round(w["start"] - lead_shift, 4))
        we = max(ws + 0.04, round(w["end"] - lead_shift, 4))
        if ws < duration_sec:
            shifted_words.append({"word": w["word"], "start": ws, "end": min(duration_sec, we)})

    # If WordBoundary ever returned empty on a voice, build proportional fallback word timings
    if not shifted_words:
        toks = full_script.split()
        total_chars = max(1, sum(len(t) for t in toks))
        t_cur = 0.08
        usable = max(1.0, (end_sec - lead_shift) - 0.12)
        for tok in toks:
            dur = usable * (len(tok) / total_chars)
            shifted_words.append({"word": tok, "start": round(t_cur, 4), "end": round(t_cur + max(0.06, dur), 4)})
            t_cur += dur

    # Re-attach sentence-ending punctuation from full_script so captions never bleed across sentences
    src_tokens = full_script.split()
    src_idx = 0
    for w in shifted_words:
        wn = _norm_token(w["word"])
        for look in range(src_idx, min(len(src_tokens), src_idx + 4)):
            if _norm_token(src_tokens[look]) == wn:
                m_p = re.search(r"([.!?—–;:,]+)$", src_tokens[look])
                if m_p:
                    w["break_after"] = bool(re.search(r"[.!?—–;:]", m_p.group(1)))
                src_idx = look + 1
                break

    aligned_beats = _align_beats_to_words(cleaned_beats, shifted_words, duration_sec)
    print(
        f"[VoiceStudio] Synthesized voice={used_voice} ({v_rate}, {v_pitch}) | "
        f"words={len(shifted_words)} | beats={len(aligned_beats)} | duration={duration_sec:.2f}s (raw={raw_dur:.2f}s)",
        flush=True,
    )
    return {
        "voice": used_voice,
        "rate": v_rate,
        "pitch": v_pitch,
        "duration_sec": duration_sec,
        "voice_mono": trimmed,
        "words": shifted_words,
        "beats": aligned_beats,
        "full_script": full_script,
    }


def _lowpass(sig: np.ndarray, cutoff_hz: float, sr: int = SAMPLE_RATE) -> np.ndarray:
    nyq = 0.5 * sr
    norm = max(0.002, min(0.95, cutoff_hz / nyq))
    b, a = butter(3, norm, btype="low")
    return filtfilt(b, a, sig).astype(np.float32)


def _add_sfx_whoosh(buf_l: np.ndarray, buf_r: np.ndarray, t0: float, rng: np.random.Generator, amp: float = 0.18, dur: float = 0.34) -> None:
    n = int(dur * SAMPLE_RATE)
    s0 = int(t0 * SAMPLE_RATE)
    if s0 >= buf_l.size or n < 64:
        return
    s1 = min(buf_l.size, s0 + n)
    m = s1 - s0
    u = np.linspace(0.0, 1.0, m, dtype=np.float32)
    env = np.maximum(0.0, np.sin(np.pi * u)) ** 1.6
    noise = rng.standard_normal(m).astype(np.float32)
    filt = _lowpass(noise, 1100.0)
    pan_l = np.sqrt(1.0 - 0.65 * u)
    pan_r = np.sqrt(0.35 + 0.65 * u)
    buf_l[s0:s1] += filt * env * amp * pan_l
    buf_r[s0:s1] += filt * env * amp * pan_r


def _add_sfx_sub_drop(buf_l: np.ndarray, buf_r: np.ndarray, t0: float, amp: float = 0.34, dur: float = 0.75) -> None:
    n = int(dur * SAMPLE_RATE)
    s0 = int(t0 * SAMPLE_RATE)
    if s0 >= buf_l.size or n < 64:
        return
    s1 = min(buf_l.size, s0 + n)
    m = s1 - s0
    tt = np.arange(m, dtype=np.float32) / float(SAMPLE_RATE)
    freq = 92.0 * np.exp(-tt * 3.8) + 38.0
    phase = 2.0 * np.pi * np.cumsum(freq) / float(SAMPLE_RATE)
    env = np.exp(-tt * 3.4) * np.minimum(1.0, tt / 0.012)
    wave_sig = (np.sin(phase) + 0.25 * np.sin(2.0 * phase)) * env * amp
    buf_l[s0:s1] += wave_sig
    buf_r[s0:s1] += wave_sig


def _add_sfx_riser(buf_l: np.ndarray, buf_r: np.ndarray, t_end: float, rng: np.random.Generator, amp: float = 0.16, dur: float = 1.35) -> None:
    t0 = max(0.0, t_end - dur)
    n = int((t_end - t0) * SAMPLE_RATE)
    s0 = int(t0 * SAMPLE_RATE)
    if s0 >= buf_l.size or n < 128:
        return
    s1 = min(buf_l.size, s0 + n)
    m = s1 - s0
    u = np.linspace(0.0, 1.0, m, dtype=np.float32)
    tt = np.arange(m, dtype=np.float32) / float(SAMPLE_RATE)
    freq = 110.0 + 340.0 * (u ** 2.2)
    phase = 2.0 * np.pi * np.cumsum(freq) / float(SAMPLE_RATE)
    noise = _lowpass(rng.standard_normal(m).astype(np.float32), 1800.0)
    env = (u ** 2.4) * np.minimum(1.0, (1.0 - u) / 0.04)
    sig = (0.55 * np.sin(phase) + 0.45 * noise) * env * amp
    buf_l[s0:s1] += sig * (0.9 + 0.1 * np.sin(2 * np.pi * 3 * tt))
    buf_r[s0:s1] += sig * (0.9 - 0.1 * np.sin(2 * np.pi * 3 * tt))


def _add_sfx_chime(buf_l: np.ndarray, buf_r: np.ndarray, t0: float, freq: float = 659.25, amp: float = 0.14, dur: float = 0.9) -> None:
    n = int(dur * SAMPLE_RATE)
    s0 = int(t0 * SAMPLE_RATE)
    if s0 >= buf_l.size or n < 64:
        return
    s1 = min(buf_l.size, s0 + n)
    m = s1 - s0
    tt = np.arange(m, dtype=np.float32) / float(SAMPLE_RATE)
    env = np.exp(-tt * 4.5) * np.minimum(1.0, tt / 0.008)
    sig = (np.sin(2 * np.pi * freq * tt) + 0.35 * np.sin(2 * np.pi * freq * 2.0 * tt)) * env * amp
    buf_l[s0:s1] += sig * 0.95
    buf_r[s0:s1] += sig * 1.05


def _add_sfx_tick(buf_l: np.ndarray, buf_r: np.ndarray, t0: float, count: int = 4, step_sec: float = 0.5, amp: float = 0.16) -> None:
    for i in range(max(1, count)):
        ti = t0 + i * step_sec
        s0 = int(ti * SAMPLE_RATE)
        n = int(0.055 * SAMPLE_RATE)
        if s0 >= buf_l.size:
            break
        s1 = min(buf_l.size, s0 + n)
        m = s1 - s0
        tt = np.arange(m, dtype=np.float32) / float(SAMPLE_RATE)
        f = 1350.0 if (i % 2 == 0) else 1050.0
        sig = np.sin(2 * np.pi * f * tt) * np.exp(-tt * 75.0) * amp
        buf_l[s0:s1] += sig * (0.85 if i % 2 == 0 else 1.05)
        buf_r[s0:s1] += sig * (1.05 if i % 2 == 0 else 0.85)


def _add_sfx_heartbeat(buf_l: np.ndarray, buf_r: np.ndarray, t0: float, cycles: int = 3, amp: float = 0.28) -> None:
    for c in range(max(1, cycles)):
        base = t0 + c * 0.88
        for offset, freq, gain in ((0.0, 56.0, 1.0), (0.22, 48.0, 0.72)):
            s0 = int((base + offset) * SAMPLE_RATE)
            n = int(0.18 * SAMPLE_RATE)
            if s0 >= buf_l.size:
                break
            s1 = min(buf_l.size, s0 + n)
            m = s1 - s0
            tt = np.arange(m, dtype=np.float32) / float(SAMPLE_RATE)
            sig = np.sin(2 * np.pi * freq * tt) * np.exp(-tt * 16.0) * np.minimum(1.0, tt / 0.01) * amp * gain
            buf_l[s0:s1] += sig
            buf_r[s0:s1] += sig


def build_mastered_soundtrack(
    voice_data: dict[str, Any],
    out_wav_path: str,
    audio_mood: str = "dark_cinematic",
    seed: int = 42,
    extra_hits: list[dict[str, Any]] | None = None,
) -> str:
    """
    Synthesizes 48 kHz stereo cinematic ambient underscore + beat- & cut-synced Foley SFX,
    sidechain-ducks smoothly under the neural narrator, and masters to -14 LUFS via FFmpeg.
    """
    dur = float(voice_data["duration_sec"])
    n_samples = int(round(dur * SAMPLE_RATE))
    rng = np.random.default_rng(int(seed) & 0xFFFFFFFF)

    # 1. Place trimmed narration into exact duration buffer
    v_raw = voice_data["voice_mono"]
    voice = np.zeros(n_samples, dtype=np.float32)
    copy_n = min(n_samples, v_raw.size)
    voice[:copy_n] = v_raw[:copy_n]
    v_peak = float(np.max(np.abs(voice))) or 1.0
    voice = (voice / v_peak) * 0.86

    # 2. Synthesize lush detuned analog dark-cinema pad bed
    mood_key = str(audio_mood or "dark_cinematic").strip().lower()
    cfg = AUDIO_MOOD_CHORDS.get(mood_key, AUDIO_MOOD_CHORDS["dark_cinematic"])
    chords = cfg["chords"]
    tt = np.arange(n_samples, dtype=np.float32) / float(SAMPLE_RATE)

    bed_l = np.zeros(n_samples, dtype=np.float32)
    bed_r = np.zeros(n_samples, dtype=np.float32)
    chord_dur = max(3.5, dur / float(len(chords)))

    for ci, freqs in enumerate(chords):
        c_start = ci * chord_dur
        c_end = min(dur, (ci + 1) * chord_dur + 0.9)
        s0 = max(0, int(c_start * SAMPLE_RATE))
        s1 = min(n_samples, int(c_end * SAMPLE_RATE))
        if s1 <= s0:
            continue
        m = s1 - s0
        tc = tt[s0:s1] - c_start
        env = np.minimum(1.0, tc / 0.65) * np.minimum(1.0, np.maximum(0.0, (c_end - c_start - tc) / 0.85))
        pad_l = np.zeros(m, dtype=np.float32)
        pad_r = np.zeros(m, dtype=np.float32)
        for fi, f0 in enumerate(freqs):
            w_amp = 0.42 if fi == 0 else (0.28 if fi == 1 else 0.16)
            pad_l += w_amp * np.sin(2.0 * np.pi * (f0 * 0.9985) * tc + fi * 0.7)
            pad_r += w_amp * np.sin(2.0 * np.pi * (f0 * 1.0015) * tc + fi * 1.1)
            if fi >= 1:
                pad_l += (w_amp * 0.25) * np.sin(2.0 * np.pi * (f0 * 2.0) * tc)
                pad_r += (w_amp * 0.25) * np.sin(2.0 * np.pi * (f0 * 2.002) * tc)
        bed_l[s0:s1] += pad_l * env
        bed_r[s0:s1] += pad_r * env

    # Subtle rhythmic side-pulse + soft warm lowpass
    pulse = 0.86 + 0.14 * np.sin(2.0 * np.pi * float(cfg["pulse_hz"]) * tt)
    bed_l = _lowpass(bed_l, float(cfg["cutoff"])) * pulse * float(cfg["bed_gain"])
    bed_r = _lowpass(bed_r, float(cfg["cutoff"])) * pulse * float(cfg["bed_gain"])

    # 3. Trigger beat-synced cinema Foley SFX
    sfx_l = np.zeros(n_samples, dtype=np.float32)
    sfx_r = np.zeros(n_samples, dtype=np.float32)
    beats = voice_data.get("beats") or []
    placed_times: list[float] = []
    for idx, beat in enumerate(beats):
        t_start = float(beat.get("start_sec", 0.0))
        t_end = float(beat.get("end_sec", t_start + 2.0))
        cue = str(beat.get("sfx") or "").lower()
        placed_times.append(t_start)
        if idx == 0:
            _add_sfx_sub_drop(sfx_l, sfx_r, 0.01, amp=0.32, dur=0.62)
            _add_sfx_whoosh(sfx_l, sfx_r, 0.01, rng, amp=0.13, dur=0.26)
        elif "boom" in cue or "drop" in cue or "impact" in cue or "twist" in cue:
            _add_sfx_sub_drop(sfx_l, sfx_r, t_start, amp=0.30, dur=0.72)
            _add_sfx_whoosh(sfx_l, sfx_r, max(0.0, t_start - 0.14), rng, amp=0.14)
        elif "riser" in cue or "swell" in cue or "build" in cue:
            _add_sfx_riser(sfx_l, sfx_r, t_end, rng, amp=0.17, dur=min(1.5, max(0.5, t_end - t_start)))
            _add_sfx_whoosh(sfx_l, sfx_r, max(0.0, t_start - 0.08), rng, amp=0.12)
        elif "tick" in cue or "clock" in cue or "count" in cue or "test" in cue:
            steps = max(2, min(10, int((t_end - t_start) / 0.55)))
            _add_sfx_tick(sfx_l, sfx_r, t_start + 0.1, count=steps, step_sec=0.52, amp=0.15)
        elif "heart" in cue or "pulse" in cue or "tension" in cue:
            cycles = max(1, min(5, int((t_end - t_start) / 0.9)))
            _add_sfx_heartbeat(sfx_l, sfx_r, t_start + 0.05, cycles=cycles, amp=0.24)
        elif "chime" in cue or "ping" in cue or "reveal" in cue or "spark" in cue:
            _add_sfx_chime(sfx_l, sfx_r, t_start, freq=587.33 if idx % 2 == 0 else 659.25, amp=0.14)
            _add_sfx_whoosh(sfx_l, sfx_r, max(0.0, t_start - 0.10), rng, amp=0.11)
        else:
            _add_sfx_whoosh(sfx_l, sfx_r, max(0.0, t_start - 0.10), rng, amp=0.13)

    # 3b. Subtle cut-synced cinema Foley for every visual shot cut (e.g. CinemaFlux 6-8 rapid cuts)
    cut_sfx_added = 0
    for hit in (extra_hits or []):
        if not isinstance(hit, dict):
            continue
        try:
            t_cut = float(hit.get("time_sec", 0.0))
        except Exception:
            continue
        if t_cut < 0.35 or t_cut >= dur - 0.15:
            continue
        if any(abs(t_cut - pt) < 0.35 for pt in placed_times):
            continue
        trans = str(hit.get("transition") or "dissolve").lower()
        cam = str(hit.get("camera") or "").lower()
        if trans == "flash" or cam == "impact_punch":
            _add_sfx_sub_drop(sfx_l, sfx_r, t_cut, amp=0.17, dur=0.38)
            _add_sfx_whoosh(sfx_l, sfx_r, max(0.0, t_cut - 0.10), rng, amp=0.10, dur=0.22)
        elif trans == "glitch":
            _add_sfx_tick(sfx_l, sfx_r, max(0.0, t_cut - 0.04), count=2, step_sec=0.055, amp=0.10)
            _add_sfx_whoosh(sfx_l, sfx_r, max(0.0, t_cut - 0.08), rng, amp=0.09, dur=0.18)
        elif trans == "whip_zoom":
            _add_sfx_whoosh(sfx_l, sfx_r, max(0.0, t_cut - 0.11), rng, amp=0.13, dur=0.24)
        else:
            _add_sfx_whoosh(sfx_l, sfx_r, max(0.0, t_cut - 0.08), rng, amp=0.08, dur=0.22)
        placed_times.append(t_cut)
        cut_sfx_added += 1
    if cut_sfx_added:
        print(f"[VoiceStudio] Synced {cut_sfx_added} cut-level cinema Foley micro-hits across visual transitions", flush=True)

    # 4. Smooth sidechain voice ducking envelope (keeps narration crystal-clear!)
    win = int(0.14 * SAMPLE_RATE)
    env_v = np.convolve(np.abs(voice), np.ones(win, dtype=np.float32) / float(win), mode="same")
    duck = np.clip(1.0 - env_v * 4.2, 0.34, 1.0)

    mix_l = voice + (bed_l * duck) + (sfx_l * (0.65 + 0.35 * duck))
    mix_r = voice + (bed_r * duck) + (sfx_r * (0.65 + 0.35 * duck))

    # Gentle seamless loop micro-fade (18ms) to prevent click on loop wrap
    fade_n = min(int(0.018 * SAMPLE_RATE), n_samples // 4)
    if fade_n > 4:
        ramp = np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
        mix_l[:fade_n] *= ramp
        mix_r[:fade_n] *= ramp
        mix_l[-fade_n:] *= ramp[::-1]
        mix_r[-fade_n:] *= ramp[::-1]

    # Soft limiter + NaN safety before FFmpeg broadcast loudnorm
    mix_l = np.nan_to_num(np.tanh(mix_l * 1.15) * 0.92, nan=0.0, posinf=0.0, neginf=0.0)
    mix_r = np.nan_to_num(np.tanh(mix_r * 1.15) * 0.92, nan=0.0, posinf=0.0, neginf=0.0)
    stereo = np.stack([mix_l, mix_r], axis=1)
    pcm = np.clip(stereo * 32767.0, -32768, 32767).astype(np.int16)

    raw_wav = f"{out_wav_path}.premaster.wav"
    with wave.open(raw_wav, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())

    # Broadcast loudness mastering (-14 LUFS, -1.5 dBTP)
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", raw_wav,
            "-af", "highpass=f=32,loudnorm=I=-14:TP=-1.5:LRA=9",
            "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le",
            out_wav_path,
        ],
        check=True,
    )
    try:
        os.remove(raw_wav)
    except OSError:
        pass
    return out_wav_path
