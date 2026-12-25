"""Build timed 2.5D anime scene manifest, Whisper Hindi captions, and mastered VO+score MP3.

Takes an uploaded ElevenLabs Hindi voiceover (assets/voiceovers/<ep>_vo.mp3), transcribes it
with OpenAI Whisper for exact word-level caption sync, aligns the episode's curated cinema cuts
onto natural speech pauses, mixes a dynamic dark-orchestral score & SFX bed via sound_design.py
with smooth VO ducking, and normalizes the final soundtrack to -14 LUFS.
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
OUTPUT_DIR = ROOT / "output"
VO_DIR = ROOT / "assets" / "voiceovers"

sys.path.insert(0, str(ROOT / "scripts"))
import sound_design  # noqa: E402

SR = sound_design.SR  # 24000 Hz


def resolve_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise RuntimeError("FFmpeg not found.") from exc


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
            try:
                return float(res.stdout.strip())
            except ValueError:
                pass
    res = subprocess.run([ffmpeg_exe, "-i", str(media_path)], capture_output=True, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", res.stderr)
    if not m:
        raise RuntimeError(f"Could not measure duration for {media_path}")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def srt_ts(sec: float) -> str:
    ms = max(0, int(round(sec * 1000)))
    h = ms // 3600000
    m = (ms // 60000) % 60
    s = (ms // 1000) % 60
    rem = ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{rem:03d}"


def chunk_words_into_cues(
    segments: List[Dict[str, Any]],
    max_chars: int = 52,
    max_dur: float = 4.2,
    min_dur: float = 0.65,
) -> List[Dict[str, Any]]:
    """Convert Whisper segments (with word timestamps when available) into crisp readable Hindi cues."""
    cues: List[Dict[str, Any]] = []
    for seg in segments:
        words = seg.get("words") or []
        if not words:
            text = " ".join(str(seg.get("text", "")).split()).strip()
            if not text:
                continue
            s0 = float(seg.get("start", 0.0))
            s1 = max(s0 + min_dur, float(seg.get("end", s0 + 1.5)))
            cues.append({"start_sec": round(s0, 3), "end_sec": round(s1, 3), "text": text})
            continue

        cur_words: List[str] = []
        c_start: float | None = None
        c_end: float = 0.0
        for w in words:
            wt = " ".join(str(w.get("word", "")).split()).strip()
            if not wt:
                continue
            ws = float(w.get("start", c_end))
            we = max(ws + 0.05, float(w.get("end", ws + 0.15)))
            if c_start is None:
                c_start = ws
            candidate = " ".join(cur_words + [wt]).strip()
            should_flush = bool(
                cur_words
                and (
                    len(candidate) > max_chars
                    or (we - c_start) > max_dur
                    or (cur_words[-1].endswith(("।", "!", "?", "...")))
                )
            )
            if should_flush:
                cues.append(
                    {
                        "start_sec": round(c_start, 3),
                        "end_sec": round(max(c_start + 0.25, c_end), 3),
                        "text": " ".join(cur_words).strip(),
                    }
                )
                cur_words = [wt]
                c_start = ws
                c_end = we
            else:
                cur_words.append(wt)
                c_end = we

        if cur_words and c_start is not None:
            cues.append(
                {
                    "start_sec": round(c_start, 3),
                    "end_sec": round(max(c_start + 0.25, c_end), 3),
                    "text": " ".join(cur_words).strip(),
                }
            )

    # Prevent overlap and merge tiny trailing fragments where appropriate
    cleaned: List[Dict[str, Any]] = []
    for c in cues:
        if not c["text"]:
            continue
        if cleaned and c["start_sec"] < cleaned[-1]["end_sec"]:
            cleaned[-1]["end_sec"] = round(max(cleaned[-1]["start_sec"] + 0.15, c["start_sec"] - 0.02), 3)
        if cleaned and (c["end_sec"] - c["start_sec"]) < 0.45 and len(cleaned[-1]["text"]) + 1 + len(c["text"]) <= max_chars + 10:
            cleaned[-1]["text"] = (cleaned[-1]["text"] + " " + c["text"]).strip()
            cleaned[-1]["end_sec"] = c["end_sec"]
        else:
            cleaned.append(c)
    return cleaned


def run_whisper(audio_path: Path, model_name: str, language: str, initial_prompt: str) -> Tuple[List[Dict[str, Any]], List[float]]:
    """Transcribe voiceover with OpenAI Whisper and collect natural pause boundary timestamps."""
    import whisper  # type: ignore

    print(f"Loading Whisper model '{model_name}' for '{audio_path.name}' (lang={language}) ...")
    model = whisper.load_model(model_name)
    result = model.transcribe(
        str(audio_path),
        language=language,
        task="transcribe",
        word_timestamps=True,
        fp16=False,
        condition_on_previous_text=True,
        initial_prompt=initial_prompt,
        verbose=False,
    )
    segments = list(result.get("segments") or [])
    cues = chunk_words_into_cues(segments)
    boundaries: List[float] = []
    for seg in segments:
        boundaries.append(round(float(seg.get("start", 0.0)), 3))
        boundaries.append(round(float(seg.get("end", 0.0)), 3))
    for c in cues:
        boundaries.append(float(c["start_sec"]))
        boundaries.append(float(c["end_sec"]))
    boundaries = sorted(set(b for b in boundaries if b > 0.0))
    print(f"Whisper produced {len(segments)} segments -> {len(cues)} balanced captions.")
    return cues, boundaries


def snap_cut_times(weights: List[float], total_dur: float, boundaries: List[float], pad_tail: float = 0.0) -> List[float]:
    """Compute monotonically increasing cut boundaries snapped near natural speech pauses."""
    n = len(weights)
    if n <= 1:
        return [0.0, total_dur]
    w_sum = sum(max(0.1, w) for w in weights)
    targets = [0.0]
    acc = 0.0
    for w in weights[:-1]:
        acc += max(0.1, w)
        targets.append(total_dur * (acc / w_sum))
    targets.append(total_dur + pad_tail)

    snapped = [0.0]
    min_gap = max(2.2, min(4.0, total_dur / (n * 1.9)))
    for i in range(1, n):
        tgt = targets[i]
        lo = snapped[-1] + min_gap
        hi = total_dur - (n - i) * min_gap
        if hi <= lo:
            snapped.append(round(max(snapped[-1] + 1.0, tgt), 3))
            continue
        cands = [b for b in boundaries if lo <= b <= hi and abs(b - tgt) <= 1.8]
        best = min(cands, key=lambda b: abs(b - tgt)) if cands else min(max(tgt, lo), hi)
        snapped.append(round(best, 3))
    snapped.append(round(total_dur + pad_tail, 3))
    return snapped


def decode_vo_pcm(audio_path: Path, ffmpeg_exe: str, sr: int = SR) -> np.ndarray:
    """Decode any audio file into mono float32 waveform at SR Hz."""
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        tmp_wav = Path(tf.name)
    try:
        subprocess.run(
            [
                ffmpeg_exe, "-y", "-i", str(audio_path),
                "-ac", "1", "-ar", str(sr), "-c:a", "pcm_s16le",
                str(tmp_wav),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        with wave.open(str(tmp_wav), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        return samples
    finally:
        if tmp_wav.exists():
            tmp_wav.unlink()


def compute_duck_envelope(vo: np.ndarray, sr: int = SR) -> np.ndarray:
    """Smooth music-bed ducking curve: lowers score cleanly when narrator speaks."""
    win = max(1, int(0.08 * sr))
    pad = (-len(vo)) % win
    padded = np.pad(vo, (0, pad))
    rms = np.sqrt(np.mean(padded.reshape(-1, win) ** 2, axis=1) + 1e-10)
    # 1.0 = silent pause (full music), 0.46 = active speech (ducked smoothly)
    active = np.clip((rms - 0.015) / 0.055, 0.0, 1.0)
    target_gain = 1.0 - 0.54 * active
    # Smooth attack/release across blocks
    env = np.empty_like(target_gain)
    cur = target_gain[0]
    for i, g in enumerate(target_gain):
        alpha = 0.42 if g < cur else 0.14  # fast duck down, smooth swell back up
        cur = cur + alpha * (g - cur)
        env[i] = cur
    full = np.repeat(env, win)[: len(vo)]
    return full.astype(np.float32)


def write_master_audio(
    vo_pcm: np.ndarray,
    bed_pcm: np.ndarray,
    out_mp3: Path,
    ffmpeg_exe: str,
    sr: int = SR,
) -> None:
    n = len(bed_pcm)
    if len(vo_pcm) < n:
        vo_padded = np.pad(vo_pcm, (0, n - len(vo_pcm)))
    else:
        vo_padded = vo_pcm[:n]

    duck = compute_duck_envelope(vo_padded, sr=sr)
    # Keep user's ElevenLabs voice rich & forward; blend cinematic score & SFX underneath
    mixed = vo_padded * 1.02 + bed_pcm * duck * 0.92
    # Gentle tail fade-out over last 0.8s
    fade_n = min(int(0.8 * sr), max(1, n // 10))
    mixed[-fade_n:] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)
    peak = float(np.max(np.abs(mixed))) if n else 1.0
    if peak > 0.98:
        mixed = mixed / peak * 0.96

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        tmp_wav = Path(tf.name)
    try:
        pcm16 = np.clip(mixed * 32767.0, -32768, 32767).astype(np.int16)
        with wave.open(str(tmp_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(pcm16.tobytes())
        subprocess.run(
            [
                ffmpeg_exe, "-y", "-i", str(tmp_wav),
                "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
                "-ac", "2", "-ar", "44100",
                "-c:a", "libmp3lame", "-b:a", "192k",
                str(out_mp3),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    finally:
        if tmp_wav.exists():
            tmp_wav.unlink()


def write_srt(cues: List[Dict[str, Any]], out_srt: Path) -> None:
    lines: List[str] = []
    for idx, c in enumerate(cues, start=1):
        lines.append(str(idx))
        lines.append(f"{srt_ts(float(c['start_sec']))} --> {srt_ts(float(c['end_sec']))}")
        lines.append(str(c["text"]).strip())
        lines.append("")
    out_srt.write_text("\n".join(lines), encoding="utf-8")


def build_vo_episode_assets(
    episode_id: str,
    audio_override: str | None = None,
    whisper_model: str = "small",
    language: str = "hi",
) -> Path:
    ep_path = EPISODES_DIR / f"{episode_id}.json"
    if not ep_path.exists():
        ep_path = Path(episode_id)
    episode = json.loads(ep_path.read_text(encoding="utf-8"))
    ep_id = str(episode["id"])

    if audio_override:
        vo_path = Path(audio_override)
        if not vo_path.is_absolute():
            vo_path = ROOT / vo_path
    else:
        vo_rel = str(episode.get("voiceover_file") or f"assets/voiceovers/{ep_id}_vo.mp3")
        vo_path = ROOT / vo_rel
    if not vo_path.exists():
        raise FileNotFoundError(f"Missing voiceover file: {vo_path}")

    ffmpeg_exe = resolve_ffmpeg()
    vo_dur = probe_duration_sec(vo_path, ffmpeg_exe)
    tail_pad = 0.65  # clean breathing room for final fade-out
    total_dur = vo_dur + tail_pad

    initial_prompt = str(
        episode.get("whisper_prompt")
        or "सीक्रेट वॉर्स, डॉक्टर डूम, बैटलवर्ल्ड, द बियॉन्डर, गैलैक्टस, कैप्टन अमेरिका, आयरन मैन, थॉर, हल्क, स्पाइडर-मैन, वेनम, मेफिस्टो, इनकर्ज़न, इलुमिनाटी, रबुम अलाल, थानोस, डॉक्टर स्ट्रेंज, रीड रिचर्ड्स।"
    )
    cues, boundaries = run_whisper(vo_path, whisper_model, language, initial_prompt)

    raw_scenes = list(episode.get("scenes") or [])
    if not raw_scenes:
        raise ValueError(f"Episode '{ep_id}' has no scenes.")
    weights = [float(s.get("weight", 1.0)) for s in raw_scenes]
    cut_pts = snap_cut_times(weights, vo_dur, boundaries, pad_tail=tail_pad)

    timed_scenes: List[Dict[str, Any]] = []
    for i, sc in enumerate(raw_scenes):
        st = cut_pts[i]
        en = cut_pts[i + 1]
        sc_cues = []
        for c in cues:
            mid = 0.5 * (float(c["start_sec"]) + float(c["end_sec"]))
            if st <= mid < en or (i == len(raw_scenes) - 1 and mid >= st):
                sc_cues.append(
                    {
                        "start_sec": round(float(c["start_sec"]), 3),
                        "end_sec": round(min(total_dur - 0.05, float(c["end_sec"])), 3),
                        "text": c["text"],
                        "color_ass": "&H00FFFFFF",
                    }
                )
        timed_scenes.append(
            {
                **sc,
                "index": i,
                "start_sec": round(st, 3),
                "duration_sec": round(max(0.8, en - st), 3),
                "cues": sc_cues,
            }
        )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_timings = OUTPUT_DIR / f"{ep_id}_timings.json"
    out_srt = OUTPUT_DIR / f"{ep_id}.srt"
    out_mp3 = OUTPUT_DIR / f"{ep_id}.mp3"

    out_timings.write_text(
        json.dumps(
            {
                "episode_id": ep_id,
                "total_duration_sec": round(total_dur, 3),
                "voiceover_source": str(vo_path.relative_to(ROOT)) if vo_path.is_relative_to(ROOT) else str(vo_path),
                "whisper_model": whisper_model,
                "cue_count": len(cues),
                "scenes": timed_scenes,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    write_srt(cues, out_srt)

    print(f"Mixing ElevenLabs VO ({vo_dur:.2f}s) + dynamic film score & SFX bed -> {out_mp3.name} ...")
    vo_pcm = decode_vo_pcm(vo_path, ffmpeg_exe, sr=SR)
    bed_pcm = sound_design.build_score_and_sfx_bed(timed_scenes, total_dur, sr=SR)
    write_master_audio(vo_pcm, bed_pcm, out_mp3, ffmpeg_exe, sr=SR)

    mb = out_mp3.stat().st_size / (1024 * 1024)
    print(f"VO ASSETS READY for {ep_id}: {out_mp3.name} ({mb:.2f} MB), {len(timed_scenes)} cuts, {len(cues)} cues, total={total_dur:.2f}s")
    return out_mp3


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Whisper timings & mastered VO+score audio for 2.5D anime episode.")
    parser.add_argument("--episode", required=True)
    parser.add_argument("--audio", default=None)
    parser.add_argument("--whisper-model", default="small", choices=["tiny", "base", "small", "medium"])
    parser.add_argument("--language", default="hi")
    args = parser.parse_args()
    build_vo_episode_assets(args.episode, audio_override=args.audio, whisper_model=args.whisper_model, language=args.language)
    return 0


if __name__ == "__main__":
    sys.exit(main())
