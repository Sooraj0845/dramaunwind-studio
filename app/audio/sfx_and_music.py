"""Procedural royalty-free background music and meme SFX synthesizer with license tracking."""

from __future__ import annotations

import json
import wave
from pathlib import Path
from typing import Dict

import numpy as np


SAMPLE_RATE = 44100


def _write_wav(path: Path, samples: np.ndarray, sample_rate: int = SAMPLE_RATE) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(samples, -0.95, 0.95)
    pcm = (clipped * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return path


class LicenseRegistry:
    """Validates that every music/SFX asset comes from an approved royalty-free license."""

    def __init__(self, registry_path: Path | None = None) -> None:
        self.registry_path = registry_path or (Path(__file__).resolve().parent / "license_registry.json")
        self.data = json.loads(self.registry_path.read_text(encoding="utf-8"))

    def is_approved(self, asset_id: str) -> bool:
        for item in self.data.get("assets", []):
            if item.get("id") == asset_id and item.get("approved_for_monetization") is True:
                return True
        return False


def synthesize_music_bed(category: str, duration_sec: float, out_wav: Path) -> Dict[str, str]:
    """Generate an original copyright-free ambient/sitcom music bed tailored to the category."""
    registry = LicenseRegistry()
    asset_id = f"synth_{category}_bed"
    if not registry.is_approved(asset_id):
        raise PermissionError(f"Audio asset '{asset_id}' is not approved in license_registry.json.")

    n = max(int(duration_sec * SAMPLE_RATE), SAMPLE_RATE)
    t = np.linspace(0.0, duration_sec, n, endpoint=False)
    rng = np.random.default_rng(7)

    if category == "mythology":
        signal = (
            0.35 * np.sin(2 * np.pi * 130.81 * t)
            + 0.25 * np.sin(2 * np.pi * 196.00 * t)
            + 0.15 * np.sin(2 * np.pi * 261.63 * t)
        ) * (0.75 + 0.25 * np.sin(2 * np.pi * 0.25 * t))
    elif category == "mystery":
        pulse = 0.5 + 0.5 * np.sin(2 * np.pi * 0.8 * t)
        signal = (
            0.45 * np.sin(2 * np.pi * 65.41 * t)
            + 0.18 * np.sin(2 * np.pi * 98.5 * t)
            + 0.08 * np.sin(2 * np.pi * 311.13 * t) * pulse
        )
    elif category in ("comedy", "sitcom"):
        # Upbeat quirky sitcom groove: bouncy marimba melody + pizzicato bass + light clap beat
        beat_len = int(SAMPLE_RATE * 0.36)
        melody = [392.00, 493.88, 523.25, 440.00, 392.00, 329.63, 392.00, 587.33]
        bass = [130.81, 130.81, 164.81, 196.00, 146.83, 146.83, 196.00, 130.81]
        signal = np.zeros(n, dtype=np.float64)
        for idx, start in enumerate(range(0, n, beat_len)):
            end = min(n, start + beat_len)
            seg_n = end - start
            bt = np.linspace(0.0, seg_n / SAMPLE_RATE, seg_n, endpoint=False)
            m_freq = melody[idx % len(melody)]
            b_freq = bass[idx % len(bass)]
            pluck = 0.30 * np.sin(2 * np.pi * m_freq * bt) * np.exp(-10.0 * bt)
            bass_note = 0.25 * np.sin(2 * np.pi * b_freq * bt) * np.exp(-6.5 * bt)
            clap = (0.14 * rng.normal(0.0, 1.0, size=seg_n) * np.exp(-32.0 * bt)) if idx % 2 == 1 else 0.0
            signal[start:end] = pluck + bass_note + clap
    else:
        step_len = int(SAMPLE_RATE * 0.375)
        arp = [220.0, 277.18, 329.63, 440.0, 329.63, 277.18]
        signal = 0.22 * np.sin(2 * np.pi * 110.0 * t)
        for idx, start in enumerate(range(0, n, step_len)):
            end = min(n, start + step_len)
            st = np.linspace(0.0, (end - start) / SAMPLE_RATE, end - start, endpoint=False)
            freq = arp[idx % len(arp)]
            signal[start:end] += 0.24 * np.sin(2 * np.pi * freq * st) * np.exp(-5.0 * st)

    fade = min(int(SAMPLE_RATE * 1.0), n // 4)
    if fade > 0:
        signal[:fade] *= np.linspace(0.0, 1.0, fade)
        signal[-fade:] *= np.linspace(1.0, 0.0, fade)

    _write_wav(out_wav, signal * 0.42)
    return {"asset_id": asset_id, "license": "CC0-1.0 / Original Work", "path": str(out_wav)}


def synthesize_sfx(cue: str, out_wav: Path) -> Path:
    """Generate original copyright-free comedy/meme SFX cues."""
    rng = np.random.default_rng(42)

    if cue in ("vine_boom", "impact"):
        dur = 0.85
        n = int(dur * SAMPLE_RATE)
        t = np.linspace(0.0, dur, n, endpoint=False)
        freq = np.linspace(115.0, 38.0, n)
        sig = np.tanh(2.2 * np.sin(2 * np.pi * np.cumsum(freq) / SAMPLE_RATE)) * np.exp(-4.2 * t)
    elif cue == "record_scratch":
        dur = 0.45
        n = int(dur * SAMPLE_RATE)
        t = np.linspace(0.0, dur, n, endpoint=False)
        freq = 360.0 + 480.0 * np.sin(2 * np.pi * 14.0 * t) * np.exp(-3.0 * t)
        sig = 0.55 * np.sin(2 * np.pi * np.cumsum(freq) / SAMPLE_RATE) * np.exp(-4.5 * t)
    elif cue == "sad_trombone":
        dur = 1.25
        n = int(dur * SAMPLE_RATE)
        sig = np.zeros(n, dtype=np.float64)
        notes = [(0.0, 0.28, 311.13), (0.28, 0.56, 293.66), (0.56, 0.84, 277.18), (0.84, 1.25, 261.63)]
        for s_t, e_t, f0 in notes:
            s_i, e_i = int(s_t * SAMPLE_RATE), int(e_t * SAMPLE_RATE)
            nt = np.linspace(0.0, e_t - s_t, e_i - s_i, endpoint=False)
            vib = 1.0 - 0.03 * (nt / max(e_t - s_t, 0.1)) + (0.015 * np.sin(2 * np.pi * 7.0 * nt) if f0 < 270 else 0.0)
            wave_f = f0 * vib
            brass = 0.45 * np.sin(2 * np.pi * np.cumsum(wave_f) / SAMPLE_RATE) + 0.18 * np.sin(4 * np.pi * np.cumsum(wave_f) / SAMPLE_RATE)
            sig[s_i:e_i] = brass * np.exp(-2.0 * nt)
    elif cue == "ba_dum_tss":
        dur = 0.90
        n = int(dur * SAMPLE_RATE)
        sig = np.zeros(n, dtype=np.float64)
        for st in (0.0, 0.18):
            si = int(st * SAMPLE_RATE)
            sn = int(0.14 * SAMPLE_RATE)
            tt = np.linspace(0.0, 0.14, sn, endpoint=False)
            sig[si : si + sn] += (0.55 * np.sin(2 * np.pi * 165.0 * tt) + 0.25 * rng.normal(0.0, 1.0, size=sn)) * np.exp(-24.0 * tt)
        ci = int(0.36 * SAMPLE_RATE)
        cn = n - ci
        ct = np.linspace(0.0, cn / SAMPLE_RATE, cn, endpoint=False)
        sig[ci:] += 0.40 * rng.normal(0.0, 1.0, size=cn) * np.exp(-5.0 * ct)
    elif cue == "dog_bark":
        dur = 0.58
        n = int(dur * SAMPLE_RATE)
        sig = np.zeros(n, dtype=np.float64)
        for st in (0.0, 0.25):
            si = int(st * SAMPLE_RATE)
            sn = int(0.18 * SAMPLE_RATE)
            tt = np.linspace(0.0, 0.18, sn, endpoint=False)
            freq = np.linspace(460.0, 210.0, sn)
            sig[si : si + sn] += 0.65 * np.tanh(1.8 * np.sin(2 * np.pi * np.cumsum(freq) / SAMPLE_RATE)) * np.exp(-14.0 * tt)
    elif cue == "whistle_blow":
        dur = 0.60
        n = int(dur * SAMPLE_RATE)
        t = np.linspace(0.0, dur, n, endpoint=False)
        freq = 2750.0 + 180.0 * np.sin(2 * np.pi * 36.0 * t)
        sig = 0.42 * np.sin(2 * np.pi * np.cumsum(freq) / SAMPLE_RATE) * np.sin(np.pi * t / dur)
    elif cue == "glass_shatter":
        dur = 0.70
        n = int(dur * SAMPLE_RATE)
        t = np.linspace(0.0, dur, n, endpoint=False)
        shards = sum(0.18 * np.sin(2 * np.pi * f * t) for f in (2100.0, 3450.0, 4820.0, 6100.0))
        sig = (0.45 * rng.normal(0.0, 1.0, size=n) * np.exp(-12.0 * t)) + shards * np.exp(-7.5 * t)
    elif cue == "dun_dun_dun":
        dur = 1.05
        n = int(dur * SAMPLE_RATE)
        sig = np.zeros(n, dtype=np.float64)
        for st, ln, f0 in ((0.0, 0.22, 220.0), (0.24, 0.22, 207.65), (0.48, 0.55, 196.0)):
            si, sn = int(st * SAMPLE_RATE), int(ln * SAMPLE_RATE)
            tt = np.linspace(0.0, ln, sn, endpoint=False)
            sig[si : si + sn] = (0.50 * np.sin(2 * np.pi * f0 * tt) + 0.25 * np.sin(2 * np.pi * f0 * 1.5 * tt)) * np.exp(-3.5 * tt)
    elif cue in ("ding_idea", "chime"):
        dur = 0.70
        n = int(dur * SAMPLE_RATE)
        t = np.linspace(0.0, dur, n, endpoint=False)
        sig = (0.55 * np.sin(2 * np.pi * 1046.5 * t) + 0.30 * np.sin(2 * np.pi * 1567.98 * t)) * np.exp(-5.0 * t)
    elif cue == "whoosh":
        dur = 0.45
        n = int(dur * SAMPLE_RATE)
        t = np.linspace(0.0, dur, n, endpoint=False)
        sig = rng.normal(0.0, 0.40, size=n) * (np.sin(np.pi * t / dur) ** 2)
    else:
        dur = 0.45
        n = int(dur * SAMPLE_RATE)
        t = np.linspace(0.0, dur, n, endpoint=False)
        freq = np.linspace(380.0, 820.0, n)
        sig = np.sin(2 * np.pi * np.cumsum(freq) / SAMPLE_RATE) * np.exp(-14.0 * t)

    return _write_wav(out_wav, sig * 0.65)
