"""Original cinematic dark-orchestral film score & SFX synthesizer for Secret Wars.

100% copyright-free procedural audio engineered with NumPy (no external samples needed):
- 6 dynamic music cues: dark_drone, tension_pulse, sorrow_strings, rebel_march, epic_climax, silence
- 9 synced cinema SFX: boom, thunder, riser, heartbeat, metal_clang, portal, glass_shatter, crowd_roar, whoosh
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List

import numpy as np

SR = 24000


def _one_pole_lowpass(sig: np.ndarray, cutoff_hz: float, sr: int = SR) -> np.ndarray:
    """Fast vectorized-ish low-pass filter (via FFT brick-wall cosine taper for speed & clean tone)."""
    if len(sig) < 64:
        return sig
    freqs = np.fft.rfftfreq(len(sig), d=1.0 / sr)
    spec = np.fft.rfft(sig)
    # Smooth cosine roll-off from cutoff*0.65 to cutoff*1.45
    lo = cutoff_hz * 0.65
    hi = cutoff_hz * 1.45
    gain = np.ones_like(freqs)
    mid = (freqs > lo) & (freqs < hi)
    gain[mid] = 0.5 * (1.0 + np.cos(math.pi * (freqs[mid] - lo) / max(1.0, hi - lo)))
    gain[freqs >= hi] = 0.0
    return np.fft.irfft(spec * gain, n=len(sig)).astype(np.float32)


def _one_pole_bandpass(sig: np.ndarray, lo_hz: float, hi_hz: float, sr: int = SR) -> np.ndarray:
    if len(sig) < 64:
        return sig
    freqs = np.fft.rfftfreq(len(sig), d=1.0 / sr)
    spec = np.fft.rfft(sig)
    gain = np.zeros_like(freqs)
    center = 0.5 * (lo_hz + hi_hz)
    half = max(1.0, 0.5 * (hi_hz - lo_hz))
    band = np.abs(freqs - center) < half * 1.4
    gain[band] = np.clip(1.0 - (np.abs(freqs[band] - center) / (half * 1.4)) ** 2, 0.0, 1.0)
    return np.fft.irfft(spec * gain, n=len(sig)).astype(np.float32)


def _saw_pad(freq: float, t: np.ndarray, detune: float = 0.004) -> np.ndarray:
    """Warm detuned dual-saw string/brass layer."""
    out = np.zeros_like(t, dtype=np.float32)
    for mult in (1.0 - detune, 1.0, 1.0 + detune):
        f = freq * mult
        phase = (t * f) % 1.0
        out += (2.0 * phase - 1.0).astype(np.float32)
    return out / 3.0


def synthesize_music_cue(cue: str, duration_sec: float, sr: int = SR) -> np.ndarray:
    """Generate one seamless dynamic film-score segment tailored to scene emotion."""
    n = max(1, int(round(duration_sec * sr)))
    if cue == "silence":
        # Tiny near-inaudible room tone so cuts feel breathtaking, never dead digital zero
        rng = np.random.default_rng(1)
        return (rng.normal(0.0, 0.0008, n)).astype(np.float32)

    t = np.linspace(0.0, duration_sec, n, endpoint=False, dtype=np.float32)
    rng = np.random.default_rng(abs(hash(cue)) % 99999)

    if cue == "dark_drone":
        # D-minor ominous Hans-Zimmer-inspired sub-bass + hollow fifth pad
        sub = 0.42 * np.sin(2 * math.pi * 36.71 * t) + 0.25 * np.sin(2 * math.pi * 55.0 * t)
        pad = _saw_pad(73.42, t) * 0.28 + _saw_pad(110.0, t) * 0.18 + _saw_pad(174.61, t) * 0.10
        pad = _one_pole_lowpass(pad, 360.0, sr)
        swell = 0.72 + 0.28 * np.sin(2 * math.pi * 0.13 * t)
        raw = (sub + pad * swell) * 0.55

    elif cue == "tension_pulse":
        # 96 BPM thriller bass ostinato + soft ticking pulse
        bpm = 96.0
        beat = 60.0 / bpm
        sub_osc = np.sin(2 * math.pi * 36.71 * t) + 0.45 * _saw_pad(73.42, t)
        sub_osc = _one_pole_lowpass(sub_osc, 290.0, sr)
        # 8th-note rhythmic pulse envelope
        step = (t % (beat / 2.0)) / (beat / 2.0)
        pulse_env = np.exp(-step * 5.2) * (0.65 + 0.35 * ((t // (beat * 4)).astype(np.int32) % 2))
        pulse = sub_osc * pulse_env * 0.65
        # Subtle high suspense tick
        tick_step = (t % beat) / beat
        tick_env = np.exp(-tick_step * 55.0)
        tick = _one_pole_bandpass(rng.normal(0.0, 1.0, n).astype(np.float32), 2800.0, 5200.0, sr) * tick_env * 0.09
        pad = _one_pole_lowpass(_saw_pad(146.83, t) * 0.16 + _saw_pad(155.56, t) * 0.11, 520.0, sr)
        raw = pulse + tick + pad * 0.45

    elif cue == "sorrow_strings":
        # Slow melancholic D-minor -> Bb -> C -> A progression (warm bowed strings)
        chords = [
            (146.83, 174.61, 220.00),  # Dm
            (116.54, 146.83, 174.61),  # Bb
            (130.81, 164.81, 196.00),  # C
            (110.00, 164.81, 220.00),  # A sus/5
        ]
        chord_len = 3.8
        raw = np.zeros(n, dtype=np.float32)
        for ci_idx in range(int(math.ceil(duration_sec / chord_len))):
            i0 = int(ci_idx * chord_len * sr)
            i1 = min(n, int((ci_idx + 1) * chord_len * sr))
            if i1 <= i0:
                continue
            seg_t = t[i0:i1] - t[i0]
            seg_dur = len(seg_t) / sr
            env = np.sin(math.pi * np.clip(seg_t / max(0.05, seg_dur), 0.0, 1.0)) ** 0.75
            c_freqs = chords[ci_idx % len(chords)]
            vib = 1.0 + 0.003 * np.sin(2 * math.pi * 4.8 * seg_t)
            chord_sig = sum(_saw_pad(f, seg_t * vib, 0.005) for f in c_freqs) / 3.0
            raw[i0:i1] += chord_sig * env * 0.48
        raw = _one_pole_lowpass(raw, 720.0, sr)
        raw += 0.16 * np.sin(2 * math.pi * 73.42 * t)

    elif cue == "rebel_march":
        # Heavy taiko war drums + low brass fifths
        bpm = 104.0
        beat = 60.0 / bpm
        b_phase = t % (beat * 2.0)
        drum_env = np.exp(-b_phase * 7.5)
        drum_freq = 92.0 * np.exp(-b_phase * 9.0) + 42.0
        drum = np.sin(2 * math.pi * drum_freq * b_phase) * drum_env * 0.75
        # Offbeat anvil/snare hit
        sn_phase = (t + beat) % (beat * 2.0)
        sn_env = np.exp(-sn_phase * 18.0)
        snare = _one_pole_bandpass(rng.normal(0.0, 1.0, n).astype(np.float32), 400.0, 2600.0, sr) * sn_env * 0.24
        brass = _saw_pad(73.42, t, 0.006) * 0.25 + _saw_pad(110.0, t, 0.006) * 0.20 + _saw_pad(146.83, t, 0.005) * 0.16
        brass = _one_pole_lowpass(brass, 620.0, sr) * (0.65 + 0.35 * np.sin(2 * math.pi * 0.22 * t))
        raw = drum + snare + brass * 0.55

    else:  # epic_climax
        bpm = 122.0
        beat = 60.0 / bpm
        kick_p = t % beat
        kick = np.sin(2 * math.pi * (115.0 * np.exp(-kick_p * 13.0) + 42.0) * kick_p) * np.exp(-kick_p * 8.0) * 0.70
        sub = 0.28 * np.sin(2 * math.pi * 36.71 * t)
        chords = [(73.42, 110.0, 146.83, 220.0), (87.31, 130.81, 174.61, 261.63), (98.0, 146.83, 196.0, 293.66)]
        c_len = 2.4
        pad = np.zeros(n, dtype=np.float32)
        for idx_c in range(int(math.ceil(duration_sec / c_len))):
            i0 = int(idx_c * c_len * sr)
            i1 = min(n, int((idx_c + 1) * c_len * sr))
            if i1 <= i0:
                continue
            st = t[i0:i1] - t[i0]
            env = np.minimum(1.0, st / 0.2) * np.minimum(1.0, (len(st) / sr - st) / 0.25 + 0.01)
            fs = chords[idx_c % len(chords)]
            pad[i0:i1] = (sum(_saw_pad(f, st, 0.006) for f in fs) / len(fs)) * env
        pad = _one_pole_lowpass(pad, 1150.0, sr)
        raw = kick + sub + pad * 0.52

    # Gentle edge fade for seamless crossfade between scenes
    fade_n = min(int(0.35 * sr), n // 4)
    if fade_n > 1:
        raw[:fade_n] *= np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
        raw[-fade_n:] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)

    peak = float(np.max(np.abs(raw))) if len(raw) else 1.0
    if peak > 1e-6:
        raw = (raw / peak) * 0.72
    return raw.astype(np.float32)


def synthesize_sfx(name: str, sr: int = SR) -> np.ndarray:
    """Create punchy, cinema-grade procedural SFX clips."""
    rng = np.random.default_rng(abs(hash(name)) % 77777)

    if name in ("boom", "vine_boom", "shock"):
        dur = 1.6
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
        sub = np.sin(2 * math.pi * (135.0 * np.exp(-3.6 * t) + 33.0) * t) * np.exp(-2.1 * t)
        brass = _one_pole_lowpass(_saw_pad(55.0, t, 0.009), 260.0, sr) * np.exp(-2.6 * t) * 0.48
        sig = sub * 0.85 + brass
    elif name == "thunder":
        dur = 2.6
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
        crack = rng.normal(0.0, 1.0, len(t)).astype(np.float32)
        crack_hi = _one_pole_bandpass(crack, 600.0, 3200.0, sr) * np.exp(-t * 9.0) * 0.55
        rumble = _one_pole_lowpass(crack, 190.0, sr) * np.exp(-t * 1.15) * (0.7 + 0.3 * np.sin(2 * math.pi * 2.7 * t)) * 1.8
        sig = crack_hi + rumble
    elif name == "riser":
        dur = 2.0
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
        f_inst = 90.0 * (8.5 ** (t / dur))
        phase = 2 * math.pi * np.cumsum(f_inst) / sr
        tone = np.sin(phase) * (t / dur) ** 2.1 * 0.45
        noise = _one_pole_bandpass(rng.normal(0.0, 1.0, len(t)).astype(np.float32), 500.0, 3500.0, sr) * (t / dur) ** 2.4 * 0.55
        sig = tone + noise
    elif name == "heartbeat":
        dur = 1.6
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
        def beat_bump(t0: float, amp: float) -> np.ndarray:
            dt = np.maximum(0.0, t - t0)
            active = (t >= t0).astype(np.float32)
            return np.sin(2 * math.pi * (64.0 * np.exp(-dt * 12.0) + 34.0) * dt) * np.exp(-dt * 13.0) * active * amp
        sig = beat_bump(0.05, 0.9) + beat_bump(0.32, 0.65) + beat_bump(0.95, 0.85) + beat_bump(1.22, 0.6)
    elif name in ("metal_clang", "sword_clash"):
        dur = 1.0
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
        sig = sum(
            np.sin(2 * math.pi * f * t) * np.exp(-t * decay) * amp
            for f, decay, amp in [(820, 9, 0.35), (1490, 12, 0.28), (2310, 15, 0.22), (3470, 18, 0.14)]
        )
        sig += _one_pole_bandpass(rng.normal(0.0, 1.0, len(t)).astype(np.float32), 1800.0, 6000.0, sr) * np.exp(-t * 24.0) * 0.35
    elif name == "portal":
        dur = 1.7
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
        env = np.sin(math.pi * t / dur) ** 1.2
        sig = (
            np.sin(2 * math.pi * (180.0 + 420.0 * t / dur) * t) * 0.35
            + np.sin(2 * math.pi * (360.0 + 840.0 * t / dur) * t) * 0.22
            + _one_pole_bandpass(rng.normal(0.0, 1.0, len(t)).astype(np.float32), 900.0, 4200.0, sr) * 0.38
        ) * env
    elif name == "glass_shatter":
        dur = 1.0
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
        n_s = _one_pole_bandpass(rng.normal(0.0, 1.0, len(t)).astype(np.float32), 1600.0, 7500.0, sr)
        sig = n_s * np.exp(-t * 6.5) * 0.9
        for shard_t in np.linspace(0.02, 0.45, 7):
            idx = int(shard_t * sr)
            ln = min(len(t) - idx, int(0.12 * sr))
            st = np.linspace(0.0, ln / sr, ln, endpoint=False)
            sig[idx:idx + ln] += np.sin(2 * math.pi * float(rng.uniform(2200, 5600)) * st) * np.exp(-st * 28.0) * 0.16
    elif name == "crowd_roar":
        dur = 2.4
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
        env = np.sin(math.pi * t / dur) ** 0.8
        sig = _one_pole_bandpass(rng.normal(0.0, 1.0, len(t)).astype(np.float32), 260.0, 1450.0, sr) * env * 1.1
    else:  # whoosh
        dur = 0.72
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
        env = np.sin(math.pi * t / dur) ** 2.0
        sig = _one_pole_bandpass(rng.normal(0.0, 1.0, len(t)).astype(np.float32), 220.0, 2600.0, sr) * env * 0.95

    peak = float(np.max(np.abs(sig))) if len(sig) else 1.0
    if peak > 1e-6:
        sig = (sig / peak) * 0.86
    return sig.astype(np.float32)


def build_score_and_sfx_bed(timings: List[Dict], total_dur: float, sr: int = SR) -> np.ndarray:
    """Assemble full dynamic score + synced SFX bed across the entire episode."""
    n_total = max(1, int(round(total_dur * sr)))
    bed = np.zeros(n_total, dtype=np.float32)
    sfx_cache: Dict[str, np.ndarray] = {}

    for sc in timings:
        st = float(sc.get("start_sec", 0.0))
        dur = max(0.3, float(sc.get("duration_sec", 3.0)))
        cue = str(sc.get("music_cue", "dark_drone"))
        i0 = max(0, int(round(st * sr)))
        i1 = min(n_total, int(round((st + dur) * sr)))
        if i1 <= i0:
            continue
        cue_sig = synthesize_music_cue(cue, (i1 - i0) / sr, sr)
        # Subtle bed gain under dialogue (silence stays ultra quiet)
        gain = 0.24 if cue in ("epic_climax", "rebel_march") else (0.19 if cue != "silence" else 0.05)
        bed[i0:i1] += cue_sig[: i1 - i0] * gain

        # Synced impact SFX
        sfx_name = str(sc.get("sfx", "")).strip()
        if sfx_name and sfx_name != "none":
            if sfx_name not in sfx_cache:
                sfx_cache[sfx_name] = synthesize_sfx(sfx_name, sr)
            s_arr = sfx_cache[sfx_name]
            if sfx_name == "riser":
                # Place riser leading INTO the end of the scene!
                r0 = max(0, i1 - len(s_arr))
                rn = min(len(s_arr), n_total - r0)
                bed[r0:r0 + rn] += s_arr[:rn] * 0.34
            else:
                sn = min(len(s_arr), n_total - i0)
                bed[i0:i0 + sn] += s_arr[:sn] * (0.38 if sfx_name in ("boom", "thunder", "glass_shatter") else 0.28)

    return np.clip(bed, -0.95, 0.95).astype(np.float32)
