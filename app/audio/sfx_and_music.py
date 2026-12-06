"""Procedural royalty-free background music and SFX synthesizer with license tracking."""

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
    """Generate an original copyright-free ambient music bed tailored to the content division."""
    registry = LicenseRegistry()
    asset_id = f"synth_{category}_bed"
    if not registry.is_approved(asset_id):
        raise PermissionError(f"Audio asset '{asset_id}' is not approved in license_registry.json.")

    n = max(int(duration_sec * SAMPLE_RATE), SAMPLE_RATE)
    t = np.linspace(0.0, duration_sec, n, endpoint=False)

    if category == "mythology":
        # Warm tanpura-style fifths drone (Sa-Pa-Sa)
        signal = (
            0.35 * np.sin(2 * np.pi * 130.81 * t)
            + 0.25 * np.sin(2 * np.pi * 196.00 * t)
            + 0.15 * np.sin(2 * np.pi * 261.63 * t)
        ) * (0.75 + 0.25 * np.sin(2 * np.pi * 0.25 * t))
    elif category == "mystery":
        # Low pulsing suspense sub-drone + slow dissonant shimmer
        pulse = 0.5 + 0.5 * np.sin(2 * np.pi * 0.8 * t)
        signal = (
            0.45 * np.sin(2 * np.pi * 65.41 * t)
            + 0.18 * np.sin(2 * np.pi * 98.5 * t)
            + 0.08 * np.sin(2 * np.pi * 311.13 * t) * pulse
        )
    elif category == "comedy":
        # Light bouncy marimba-like plucks
        beat_len = int(SAMPLE_RATE * 0.5)
        notes = [261.63, 329.63, 392.00, 329.63, 293.66, 349.23, 392.00, 523.25]
        signal = np.zeros(n, dtype=np.float64)
        for idx, start in enumerate(range(0, n, beat_len)):
            end = min(n, start + beat_len)
            bt = np.linspace(0.0, (end - start) / SAMPLE_RATE, end - start, endpoint=False)
            freq = notes[idx % len(notes)]
            env = np.exp(-9.0 * bt)
            signal[start:end] = 0.38 * np.sin(2 * np.pi * freq * bt) * env
    else:
        # Science/AI futuristic warm synth arpeggio + pad
        step_len = int(SAMPLE_RATE * 0.375)
        arp = [220.0, 277.18, 329.63, 440.0, 329.63, 277.18]
        signal = 0.22 * np.sin(2 * np.pi * 110.0 * t)
        for idx, start in enumerate(range(0, n, step_len)):
            end = min(n, start + step_len)
            st = np.linspace(0.0, (end - start) / SAMPLE_RATE, end - start, endpoint=False)
            freq = arp[idx % len(arp)]
            signal[start:end] += 0.24 * np.sin(2 * np.pi * freq * st) * np.exp(-5.0 * st)

    # Smooth fade in/out
    fade = min(int(SAMPLE_RATE * 1.2), n // 4)
    if fade > 0:
        signal[:fade] *= np.linspace(0.0, 1.0, fade)
        signal[-fade:] *= np.linspace(1.0, 0.0, fade)

    _write_wav(out_wav, signal * 0.45)
    return {"asset_id": asset_id, "license": "CC0-1.0 / Original Work", "path": str(out_wav)}


def synthesize_sfx(cue: str, out_wav: Path) -> Path:
    """Generate short original SFX cue (impact, whoosh, chime, pop, glitch)."""
    dur = 0.65
    n = int(dur * SAMPLE_RATE)
    t = np.linspace(0.0, dur, n, endpoint=False)
    rng = np.random.default_rng(42)

    if cue == "impact":
        freq = np.linspace(140.0, 42.0, n)
        sig = np.sin(2 * np.pi * np.cumsum(freq) / SAMPLE_RATE) * np.exp(-6.5 * t)
    elif cue == "whoosh":
        noise = rng.normal(0.0, 0.35, size=n)
        env = np.sin(np.pi * t / dur) ** 2
        sig = noise * env
    elif cue == "pop":
        freq = np.linspace(380.0, 820.0, n)
        sig = np.sin(2 * np.pi * np.cumsum(freq) / SAMPLE_RATE) * np.exp(-14.0 * t)
    elif cue == "glitch":
        sig = np.sign(np.sin(2 * np.pi * 440.0 * t)) * 0.25 * ((t * 25).astype(int) % 2) * np.exp(-5.0 * t)
    else:  # chime
        sig = (0.5 * np.sin(2 * np.pi * 880.0 * t) + 0.3 * np.sin(2 * np.pi * 1320.0 * t)) * np.exp(-4.5 * t)

    return _write_wav(out_wav, sig * 0.55)
