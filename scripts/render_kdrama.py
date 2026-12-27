"""Cinema-grade Bihar Winter K-Drama renderer (Flow AI dialogue + original romantic piano/strings BG).

Features:
  - Preserves 100% of native Flow AI (Veo 3.1) Hindi/Bihari spoken dialogues & lip-sync emotion.
  - Smooth 0.30s filmic cross-dissolves (xfade + acrossfade) between every shot.
  - Composes an original, copyright-free continuous ROMANTIC WINTER instrumental score
    (warm felt piano arpeggios + delicate celesta/acoustic pluck + velvety strings pad + lush hall tail)
    in classic K-drama Fmaj7 -> Dm7 -> Bbmaj7 -> Csus4/C harmony. NO rain, NO thunder, NO bass drops!
  - Envelope-following sidechain ducking keeps dialogues crystal clear while music swells in pauses.
  - Delicate K-drama warm-cream Hindi subtitles via OpenAI Whisper (NO bulky black boxes).
  - Warm dry golden-hour Bihar winter color grade, mastered to -14 LUFS.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
EPISODES_DIR = ROOT / "episodes"
BG_DIR = ROOT / "assets" / "backgrounds"
OUTPUT_DIR = ROOT / "output"

SR = 48000
XFADE_SEC = 0.30


def resolve_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise RuntimeError("FFmpeg not found on PATH.")


def probe_duration_sec(media_path: Path, ffmpeg_exe: str) -> float:
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        res = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(media_path),
            ],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0 and res.stdout.strip():
            return float(res.stdout.strip())
    res = subprocess.run([ffmpeg_exe, "-i", str(media_path)], capture_output=True, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", res.stderr)
    if not m:
        raise RuntimeError(f"Could not measure duration for {media_path}")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def has_audio_stream(media_path: Path, ffmpeg_exe: str) -> bool:
    res = subprocess.run([ffmpeg_exe, "-i", str(media_path)], capture_output=True, text=True)
    return "Audio:" in res.stderr


def midi_to_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def synthesize_felt_piano_note(freq: float, dur_s: float, vel: float = 0.5, sr: int = SR) -> np.ndarray:
    """Warm muffled felt-piano timbre (soft attack, gentle harmonics, natural exponential decay)."""
    n = max(1, int(dur_s * sr))
    t = np.arange(n, dtype=np.float32) / sr
    att = np.minimum(1.0, t / 0.018)
    decay_rate = 1.15 + (freq / 600.0) * 0.9
    env = att * np.exp(-t * decay_rate)
    # Soft felt hammer fundamental + warm low harmonics
    sig = (
        0.72 * np.sin(2.0 * math.pi * freq * t)
        + 0.21 * np.sin(2.0 * math.pi * freq * 2.0 * t) * np.exp(-t * 1.6)
        + 0.06 * np.sin(2.0 * math.pi * freq * 3.0 * t) * np.exp(-t * 2.8)
    )
    # Gentle warm key shimmer (slight detune)
    sig += 0.08 * np.sin(2.0 * math.pi * (freq * 1.0018) * t) * np.exp(-t * decay_rate * 1.1)
    # Smooth end fade so zero clicks
    fade_n = min(n, int(0.06 * sr))
    if fade_n > 0:
        env[-fade_n:] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)
    return (sig * env * vel).astype(np.float32)


def synthesize_celesta_sparkle(freq: float, dur_s: float, vel: float = 0.22, sr: int = SR) -> np.ndarray:
    """Delicate music-box / celesta twinkle for romantic K-drama eye-contact beats."""
    n = max(1, int(dur_s * sr))
    t = np.arange(n, dtype=np.float32) / sr
    att = np.minimum(1.0, t / 0.008)
    env = att * np.exp(-t * 2.2)
    sig = (
        0.80 * np.sin(2.0 * math.pi * freq * t)
        + 0.16 * np.sin(2.0 * math.pi * freq * 4.0 * t) * np.exp(-t * 5.0)
        + 0.04 * np.sin(2.0 * math.pi * freq * 2.0 * t)
    )
    fade_n = min(n, int(0.05 * sr))
    if fade_n > 0:
        env[-fade_n:] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)
    return (sig * env * vel).astype(np.float32)


def synthesize_string_pad_chord(midis: List[float], dur_s: float, vel: float = 0.11, sr: int = SR) -> np.ndarray:
    """Lush, airy stereo string ensemble pad (warm breathing envelope)."""
    n = max(1, int(dur_s * sr))
    t = np.arange(n, dtype=np.float32) / sr
    att_s = min(1.3, dur_s * 0.30)
    rel_s = min(1.4, dur_s * 0.32)
    env = np.ones(n, dtype=np.float32)
    att_n = max(1, int(att_s * sr))
    rel_n = max(1, int(rel_s * sr))
    env[:att_n] = np.sin(np.linspace(0.0, math.pi * 0.5, att_n, dtype=np.float32))
    env[-rel_n:] = np.cos(np.linspace(0.0, math.pi * 0.5, rel_n, dtype=np.float32))

    # Slow delicate vibrato + dual detuned voices for lush warmth
    vib = 0.0022 * np.sin(2.0 * math.pi * 4.6 * t)
    left = np.zeros(n, dtype=np.float32)
    right = np.zeros(n, dtype=np.float32)
    for i, m in enumerate(midis):
        f = midi_to_hz(m)
        ph_l = 2.0 * math.pi * f * (1.0 - 0.0014) * t + vib
        ph_r = 2.0 * math.pi * f * (1.0 + 0.0014) * t - vib
        w_l = 0.72 * np.sin(ph_l) + 0.22 * np.sin(2.0 * ph_l) + 0.06 * np.sin(3.0 * ph_l)
        w_r = 0.72 * np.sin(ph_r) + 0.22 * np.sin(2.0 * ph_r) + 0.06 * np.sin(3.0 * ph_r)
        pan = 0.35 + 0.30 * (i / max(1, len(midis) - 1))
        left += w_l * (1.0 - pan * 0.45)
        right += w_r * (0.55 + pan * 0.45)

    scale = (vel / max(1.0, len(midis))) * env
    return np.stack([left * scale, right * scale], axis=1).astype(np.float32)


def add_stereo_reverb(stereo: np.ndarray, sr: int = SR, mix: float = 0.34) -> np.ndarray:
    """Lush velvet concert-hall multi-tap delay diffusion (fast, warm, zero metallic ring)."""
    n = stereo.shape[0]
    wet = np.zeros_like(stereo)
    taps = [
        (0.053, 0.32, 0),
        (0.089, 0.26, 1),
        (0.137, 0.22, 0),
        (0.193, 0.18, 1),
        (0.271, 0.15, 0),
        (0.367, 0.11, 1),
        (0.491, 0.08, 0),
    ]
    for delay_s, gain, swap in taps:
        d = int(delay_s * sr)
        if d >= n:
            continue
        if swap:
            wet[d:, 0] += stereo[:-d, 1] * gain
            wet[d:, 1] += stereo[:-d, 0] * gain
        else:
            wet[d:, 0] += stereo[:-d, 0] * gain
            wet[d:, 1] += stereo[:-d, 1] * gain
    # Gentle low-pass smoothing on reverb tail so it feels silky and warm
    kernel = np.ones(11, dtype=np.float32) / 11.0
    wet[:, 0] = np.convolve(wet[:, 0], kernel, mode="same")
    wet[:, 1] = np.convolve(wet[:, 1], kernel, mode="same")
    return stereo * (1.0 - mix * 0.45) + wet * mix


def build_romantic_winter_score(
    total_dur: float,
    climax_start_ratio: float = 0.62,
    climax_end_ratio: float = 0.90,
    sr: int = SR,
) -> np.ndarray:
    """Compose a continuous heartwarming Bihar Winter K-drama piano & strings soundtrack."""
    n_total = int(math.ceil(total_dur * sr))
    score = np.zeros((n_total, 2), dtype=np.float32)

    # Classic K-drama warm romantic chords (Fmaj7 -> Dm7 -> Bbmaj7 -> Csus4/C)
    # Voiced softly in middle register so dialogue frequencies breathe naturally.
    bars = [
        {"bass": 41, "pad": [53, 57, 60, 64], "arp": [60, 64, 69, 72, 69, 64], "mel": [(0.0, 76), (2.2, 72)]},   # Fmaj7
        {"bass": 38, "pad": [50, 57, 60, 65], "arp": [57, 62, 65, 69, 65, 62], "mel": [(0.5, 74), (2.5, 69)]},   # Dm7
        {"bass": 46, "pad": [53, 58, 62, 65], "arp": [58, 62, 65, 69, 65, 62], "mel": [(0.0, 70), (2.0, 72)]},   # Bbmaj7
        {"bass": 48, "pad": [55, 60, 62, 67], "arp": [60, 62, 67, 72, 67, 60], "mel": [(0.8, 72), (2.6, 67)]},   # Csus4/C
        {"bass": 45, "pad": [52, 57, 60, 64], "arp": [57, 60, 64, 67, 64, 60], "mel": [(0.0, 76), (2.0, 74)]},   # Am7
        {"bass": 38, "pad": [50, 57, 62, 65], "arp": [57, 62, 65, 69, 65, 62], "mel": [(0.4, 72), (2.4, 69)]},   # Dm7
        {"bass": 46, "pad": [53, 58, 62, 69], "arp": [58, 62, 65, 70, 69, 65], "mel": [(0.0, 74), (2.2, 72)]},   # Bbmaj9
        {"bass": 48, "pad": [55, 60, 64, 67], "arp": [60, 64, 67, 72, 67, 64], "mel": [(0.0, 72), (2.0, 76)]},   # Cmaj
    ]

    bar_sec = 4.2  # ~57 BPM tender K-drama ballad feel
    t_cur = 0.0
    bar_idx = 0

    def place_mono(start_s: float, clip: np.ndarray, pan: float = 0.5) -> None:
        i0 = int(start_s * sr)
        if i0 >= n_total:
            return
        i1 = min(n_total, i0 + clip.shape[0])
        seg = clip[: i1 - i0]
        score[i0:i1, 0] += seg * (1.0 - pan * 0.65)
        score[i0:i1, 1] += seg * (0.35 + pan * 0.65)

    while t_cur < total_dur:
        b = bars[bar_idx % len(bars)]
        ratio = t_cur / max(1.0, total_dur)
        in_climax = (climax_start_ratio <= ratio <= climax_end_ratio)
        # Gentle dynamic swell curve
        dyn = 1.0
        if ratio < 0.10:
            dyn = 0.65 + 0.35 * (ratio / 0.10)
        elif in_climax:
            dyn = 1.24
        elif ratio > 0.90:
            dyn = 1.05

        # Lush string pad backing chord (gentle overlap)
        pad_dur = min(bar_sec + 1.0, total_dur - t_cur + 0.4)
        pad_vel = (0.14 if in_climax else 0.10) * dyn
        pad_clip = synthesize_string_pad_chord(b["pad"], max(0.5, pad_dur), vel=pad_vel, sr=sr)
        i0 = int(t_cur * sr)
        i1 = min(n_total, i0 + pad_clip.shape[0])
        score[i0:i1] += pad_clip[: i1 - i0]

        # Warm bass anchor note on beat 1
        bass_clip = synthesize_felt_piano_note(midi_to_hz(b["bass"]), 3.9, vel=0.16 * dyn, sr=sr)
        place_mono(t_cur, bass_clip, pan=0.45)

        # Flowing felt-piano arpeggio (classic tender K-drama motion)
        step_s = bar_sec / len(b["arp"])
        for k, midi in enumerate(b["arp"]):
            note_t = t_cur + k * step_s
            if note_t >= total_dur:
                break
            vel = (0.20 if k == 0 else 0.15) * dyn
            pan = 0.25 + 0.50 * (k / max(1, len(b["arp"]) - 1))
            note = synthesize_felt_piano_note(midi_to_hz(midi), 2.8, vel=vel, sr=sr)
            place_mono(note_t, note, pan=pan)

        # Soft high felt-piano / celesta melody sparkle (stronger in romantic climax!)
        for off_s, mel_m in b["mel"]:
            mt = t_cur + off_s
            if mt >= total_dur:
                break
            if bar_idx >= 1 or in_climax:
                p_note = synthesize_felt_piano_note(midi_to_hz(mel_m), 3.1, vel=0.14 * dyn, sr=sr)
                place_mono(mt, p_note, pan=0.58)
            if in_climax or (bar_idx % 2 == 1 and off_s == 0.0):
                cel = synthesize_celesta_sparkle(midi_to_hz(mel_m + 12), 2.4, vel=0.10 * dyn, sr=sr)
                place_mono(mt + 0.02, cel, pan=0.68)

        t_cur += bar_sec
        bar_idx += 1

    # Add warm hall tail & soft gentle intro/outro fade
    score = add_stereo_reverb(score, sr=sr, mix=0.36)
    fi = min(n_total, int(1.4 * sr))
    fo = min(n_total, int(2.6 * sr))
    score[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
    score[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]

    # Gentle normalize before mixing with dialogue
    peak = float(np.max(np.abs(score)) + 1e-6)
    score = score * (0.58 / peak)
    return score


def load_wav_stereo(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        ch = w.getnchannels()
        n = w.getnframes()
        raw = w.readframes(n)
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch == 1:
        return np.stack([arr, arr], axis=1)
    return arr.reshape(-1, ch)[:, :2]


def write_wav_stereo(path: Path, data: np.ndarray, sr: int = SR) -> None:
    clipped = np.clip(data, -0.99, 0.99)
    pcm = (clipped * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def envelope_duck(dialogue: np.ndarray, score: np.ndarray, sr: int = SR) -> np.ndarray:
    """Smoothly duck romantic score under Flow AI dialogue, swelling lovingly in pauses."""
    mono = np.mean(np.abs(dialogue), axis=1)
    # Fast RMS-like envelope smoothed with moving average (~0.22s window)
    win = max(1, int(0.22 * sr))
    cs = np.cumsum(np.insert(mono, 0, 0.0))
    env = (cs[win:] - cs[:-win]) / float(win)
    pad_l = win // 2
    pad_r = mono.shape[0] - env.shape[0] - pad_l
    env = np.pad(env, (pad_l, max(0, pad_r)), mode="edge")[: mono.shape[0]]

    # Speaking threshold: quiet ambient ~0.01, speech ~0.05-0.25
    speech_amt = np.clip((env - 0.018) / 0.075, 0.0, 1.0)
    # Score stays at 0.34 in pauses/glances, smoothly dips to 0.13 during dialogue lines
    gain = 0.34 - 0.21 * speech_amt
    # Final smoothing (~0.35s) so ducking breathes musically with zero pumping!
    win2 = max(1, int(0.35 * sr))
    cs2 = np.cumsum(np.insert(gain, 0, 0.0))
    gain_smooth = (cs2[win2:] - cs2[:-win2]) / float(win2)
    pl2 = win2 // 2
    pr2 = gain.shape[0] - gain_smooth.shape[0] - pl2
    gain_smooth = np.pad(gain_smooth, (pl2, max(0, pr2)), mode="edge")[: gain.shape[0]]

    n = min(dialogue.shape[0], score.shape[0])
    mixed = dialogue[:n] * 1.08 + score[:n] * gain_smooth[:n, None]
    peak = float(np.max(np.abs(mixed)) + 1e-6)
    if peak > 0.94:
        mixed *= 0.94 / peak
    return mixed.astype(np.float32)


def ass_ts(sec: float) -> str:
    cs = max(0, int(round(sec * 100)))
    return f"{cs // 360000}:{(cs // 6000) % 60:02d}:{(cs // 100) % 60:02d}.{cs % 100:02d}"


def srt_ts(sec: float) -> str:
    ms = max(0, int(round(sec * 1000)))
    return f"{ms // 3600000:02d}:{(ms // 60000) % 60:02d}:{(ms // 1000) % 60:02d},{ms % 1000:03d}"


def wrap_hindi(text: str, max_chars: int = 34) -> str:
    words = text.split()
    lines: List[str] = []
    cur = ""
    for w in words:
        cand = (cur + " " + w).strip()
        if cur and len(cand) > max_chars:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return r"\N".join(lines)


def build_kdrama_ass(
    cues: List[Dict[str, Any]],
    series_title: str,
    ep_title: str,
    out_ass: Path,
    w: int = 1080,
    h: int = 1920,
) -> None:
    """Delicate Netflix K-drama warm-cream Hindi subtitles + soft opening episode card."""
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {w}",
        f"PlayResY: {h}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        # Delicate cream-white subtitle with whisper-soft dark outline & drop shadow (zero boxy bar!)
        "Style: Sub,Noto Sans Devanagari,46,&H00F2FAFF,&H00FFFFFF,&H66221810,&H80000000,1,0,0,0,100,100,0,0,1,2.6,1.8,2,80,80,220,1",
        # Soft warm gold opening title kicker
        "Style: Kicker,Noto Sans,30,&H00A8DCFF,&H00FFFFFF,&H66221810,&H00000000,1,0,0,0,100,100,4,0,1,1.8,1.2,8,60,60,150,1",
        # Gentle Hindi episode title card
        "Style: EpTitle,Noto Sans Devanagari,56,&H00FFFFFF,&H00FFFFFF,&H7720160E,&H55000000,1,0,0,0,100,100,0,0,1,3.0,2.2,8,60,60,198,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        f"Dialogue: 4,{ass_ts(0.35)},{ass_ts(3.85)},Kicker,,0,0,0,,{{\\fad(450,550)}}{series_title}",
        f"Dialogue: 4,{ass_ts(0.55)},{ass_ts(3.85)},EpTitle,,0,0,0,,{{\\fad(450,550)}}{ep_title}",
    ]
    for c in cues:
        s0 = float(c["start_sec"])
        s1 = max(s0 + 0.45, float(c["end_sec"]))
        txt = wrap_hindi(str(c["text"]).strip(), max_chars=30)
        if txt:
            lines.append(f"Dialogue: 3,{ass_ts(s0)},{ass_ts(s1)},Sub,,0,0,0,,{{\\fad(120,140)}}{txt}")
    out_ass.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_whisper_cues(wav_path: Path, model_name: str, prompt: str) -> List[Dict[str, Any]]:
    import whisper  # type: ignore

    print(f"Transcribing Flow dialogue with Whisper '{model_name}' (hi) ...")
    model = whisper.load_model(model_name)
    res = model.transcribe(
        str(wav_path),
        language="hi",
        initial_prompt=prompt,
        word_timestamps=True,
        fp16=False,
        condition_on_previous_text=False,
    )
    cues: List[Dict[str, Any]] = []
    for seg in res.get("segments") or []:
        words = seg.get("words") or []
        if not words:
            t = " ".join(str(seg.get("text", "")).split()).strip()
            if t:
                cues.append({"start_sec": float(seg["start"]), "end_sec": float(seg["end"]), "text": t})
            continue
        cur: List[str] = []
        cs: float | None = None
        ce = 0.0
        for wd in words:
            wt = " ".join(str(wd.get("word", "")).split()).strip()
            if not wt:
                continue
            ws = float(wd.get("start", ce))
            we = max(ws + 0.08, float(wd.get("end", ws + 0.15)))
            if cs is None:
                cs = ws
            cand = " ".join(cur + [wt]).strip()
            if cur and (len(cand) > 42 or (we - cs) > 3.6):
                cues.append({"start_sec": round(cs, 3), "end_sec": round(ce, 3), "text": " ".join(cur)})
                cur = [wt]
                cs = ws
            else:
                cur.append(wt)
            ce = we
        if cur and cs is not None:
            cues.append({"start_sec": round(cs, 3), "end_sec": round(ce, 3), "text": " ".join(cur)})
    print(f"  Whisper extracted {len(cues)} delicate Hindi subtitle cues.")
    return cues


def render_kdrama_episode(episode_id: str, whisper_model: str = "small", fps: int = 24) -> Path:
    ep_path = EPISODES_DIR / f"{episode_id}.json"
    ep = json.loads(ep_path.read_text(encoding="utf-8"))
    ep_id = str(ep["id"])
    clips = [BG_DIR / c for c in ep["clips"]]
    for p in clips:
        if not p.exists():
            raise FileNotFoundError(f"Missing Flow clip: {p}")

    ffmpeg = resolve_ffmpeg()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_mp4 = OUTPUT_DIR / f"{ep_id}.mp4"
    out_srt = OUTPUT_DIR / f"{ep_id}.srt"
    out_thumb = OUTPUT_DIR / f"{ep_id}_thumb.jpg"

    w, h = 1080, 1920

    with tempfile.TemporaryDirectory(prefix=f"kdrama_{ep_id}_") as tmp:
        td = Path(tmp)
        norm_clips: List[Path] = []
        durs: List[float] = []

        # 1. Normalize every Veo clip to 1080x1920 24fps + 48kHz stereo warm-cleaned dialogue
        for i, src in enumerate(clips):
            out_c = td / f"clip_{i:02d}.mp4"
            dur = max(1.0, probe_duration_sec(src, ffmpeg))
            has_aud = has_audio_stream(src, ffmpeg)
            # Crisp dry golden winter color grade (ZERO dark blue gloom!)
            vf = (
                f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={w}:{h},fps={fps},unsharp=3:3:0.30:3:3:0.0,"
                f"eq=contrast=1.03:saturation=1.08:gamma_r=1.04:gamma_g=1.01:gamma_b=0.95,"
                f"vignette=PI/8.5,format=yuv420p"
            )
            if has_aud:
                af = "highpass=f=85,equalizer=f=2400:t=q:w=1.4:g=2.0,acompressor=threshold=-20dB:ratio=2.5:attack=10:release=140,aresample=48000"
                cmd = [
                    ffmpeg, "-y", "-loglevel", "error", "-i", str(src),
                    "-vf", vf, "-af", af,
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
                    "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-ar", "48000",
                    str(out_c),
                ]
            else:
                cmd = [
                    ffmpeg, "-y", "-loglevel", "error", "-i", str(src),
                    "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                    "-shortest", "-vf", vf,
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
                    "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-ar", "48000",
                    str(out_c),
                ]
            subprocess.run(cmd, check=True)
            norm_clips.append(out_c)
            durs.append(probe_duration_sec(out_c, ffmpeg))

        # 2. Stitch all clips with smooth 0.30s filmic cross-dissolves (xfade + acrossfade)
        stitched_v = td / "stitched_clean.mp4"
        inputs: List[str] = []
        for p in norm_clips:
            inputs.extend(["-i", str(p)])

        if len(norm_clips) == 1:
            shutil.copy(norm_clips[0], stitched_v)
        else:
            v_chains: List[str] = []
            a_chains: List[str] = []
            offset = durs[0] - XFADE_SEC
            v_prev = "[0:v]"
            a_prev = "[0:a]"
            for i in range(1, len(norm_clips)):
                v_out = f"[v{i}]"
                a_out = f"[a{i}]"
                v_chains.append(f"{v_prev}[{i}:v]xfade=transition=fade:duration={XFADE_SEC:.2f}:offset={offset:.3f}{v_out}")
                a_chains.append(f"{a_prev}[{i}:a]acrossfade=d={XFADE_SEC:.2f}:c1=tri:c2=tri{a_out}")
                v_prev = v_out
                a_prev = a_out
                if i < len(norm_clips) - 1:
                    offset += durs[i] - XFADE_SEC
            fc = ";".join(v_chains + a_chains)
            subprocess.run(
                [
                    ffmpeg, "-y", "-loglevel", "error", *inputs,
                    "-filter_complex", fc,
                    "-map", v_prev, "-map", a_prev,
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
                    "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-ar", "48000",
                    str(stitched_v),
                ],
                check=True,
            )

        total_dur = probe_duration_sec(stitched_v, ffmpeg)
        print(f"Stitched {len(norm_clips)} dialogue clips cleanly -> {total_dur:.2f}s")

        # 3. Extract pure Flow dialogue track -> transcribe Hindi subtitles -> compose continuous romantic score
        dlg_wav = td / "dialogue.wav"
        subprocess.run(
            [ffmpeg, "-y", "-loglevel", "error", "-i", str(stitched_v), "-ac", "2", "-ar", str(SR), str(dlg_wav)],
            check=True,
        )
        cues = run_whisper_cues(dlg_wav, whisper_model, str(ep.get("whisper_prompt", "")))

        srt_blocks = []
        for idx, c in enumerate(cues, start=1):
            srt_blocks.append(f"{idx}\n{srt_ts(c['start_sec'])} --> {srt_ts(c['end_sec'])}\n{c['text']}\n")
        out_srt.write_text("\n".join(srt_blocks), encoding="utf-8")

        dlg_pcm = load_wav_stereo(dlg_wav)
        print("Composing original romantic winter felt-piano & strings BG score ...")
        score_pcm = build_romantic_winter_score(
            total_dur=len(dlg_pcm) / SR,
            climax_start_ratio=float(ep.get("climax_start_ratio", 0.62)),
            climax_end_ratio=float(ep.get("climax_end_ratio", 0.90)),
            sr=SR,
        )
        mixed_pcm = envelope_duck(dlg_pcm, score_pcm, sr=SR)
        mixed_wav = td / "mixed_raw.wav"
        write_wav_stereo(mixed_wav, mixed_pcm, sr=SR)

        # 4. Burn delicate K-drama Hindi subtitles + master audio to -14 LUFS
        ass_path = td / "kdrama.ass"
        build_kdrama_ass(
            cues=cues,
            series_title=str(ep.get("series_kicker", "PATNA WINTERS")),
            ep_title=str(ep.get("episode_card_title", ep.get("title", ep_id))),
            out_ass=ass_path,
            w=w,
            h=h,
        )
        ass_esc = str(ass_path).replace("\\", "/").replace(":", r"\:")
        fade_out_st = max(0.3, total_dur - 0.85)
        vf_final = f"ass='{ass_esc}',fade=t=in:st=0:d=0.45,fade=t=out:st={fade_out_st:.3f}:d=0.80"
        af_final = f"loudnorm=I=-14:TP=-1.5:LRA=9,afade=t=out:st={max(0.3, total_dur - 0.95):.3f}:d=0.90"

        subprocess.run(
            [
                ffmpeg, "-y", "-loglevel", "error",
                "-i", str(stitched_v), "-i", str(mixed_wav),
                "-map", "0:v", "-map", "1:a",
                "-vf", vf_final, "-af", af_final,
                "-c:v", "libx264", "-preset", "fast", "-crf", "21", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                "-movflags", "+faststart",
                str(out_mp4),
            ],
            check=True,
        )

        # 5. Extract crisp poster thumbnail frame from hero clip
        hero_name = str(ep.get("thumbnail_clip") or ep["clips"][0])
        subprocess.run(
            [
                ffmpeg, "-y", "-loglevel", "error",
                "-ss", "1.5", "-i", str(BG_DIR / hero_name),
                "-frames:v", "1", "-q:v", "2", str(out_thumb),
            ],
            check=True,
        )

    mb = out_mp4.stat().st_size / (1024 * 1024)
    print(f"K-DRAMA COMPLETE: {out_mp4.name} ({mb:.1f} MB, {total_dur:.2f}s)")
    return out_mp4


def main() -> int:
    parser = argparse.ArgumentParser(description="Render romantic winter K-drama episode from Flow AI clips.")
    parser.add_argument("--episode", required=True)
    parser.add_argument("--whisper-model", default="small", choices=["tiny", "base", "small"])
    parser.add_argument("--fps", type=int, default=24)
    args = parser.parse_args()
    render_kdrama_episode(args.episode, whisper_model=args.whisper_model, fps=args.fps)
    return 0


if __name__ == "__main__":
    sys.exit(main())
