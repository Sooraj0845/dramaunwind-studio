"""Generate multi-character Hindi/English anime voiceover + dynamic film score + SFX + ASS/SRT captions.

Primary engine: edge-tts (zero model download, fast on CPU/GitHub Actions runners).
Optional fallback: kokoro-onnx.
Applies per-character FFmpeg audio FX (e.g. iron-mask metallic reverb for Doctor Doom, bunker radio punch for Fury),
mixes original multi-layer dark orchestral score + synced cinema SFX, and masters to -14 LUFS.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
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
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from sound_design import SR, build_score_and_sfx_bed  # noqa: E402

# Distinct character voice cast & acting parameters (edge-tts)
CHARACTER_CAST: Dict[str, Dict[str, str]] = {
    "NARRATOR": {
        "voice": "hi-IN-MadhurNeural",
        "rate": "-6%",
        "pitch": "-9Hz",
        "fx": "equalizer=f=120:t=q:w=1.2:g=3.5,equalizer=f=3200:t=q:w=1.5:g=1.8",
        "color_ass": "&H00FFFFFF",
        "label": "",
    },
    "DOOM": {
        "voice": "hi-IN-MadhurNeural",
        "rate": "-14%",
        "pitch": "-17Hz",
        "fx": (
            "equalizer=f=95:t=q:w=1.0:g=6.0,equalizer=f=1100:t=q:w=2.0:g=3.0,"
            "aecho=0.8:0.75:38|76:0.28|0.16,acompressor=threshold=-18dB:ratio=4"
        ),
        "color_ass": "&H0055E8B8",  # emerald-gold
        "label": "DOCTOR DOOM",
    },
    "STEVE": {
        "voice": "hi-IN-MadhurNeural",
        "rate": "-3%",
        "pitch": "-4Hz",
        "fx": "equalizer=f=180:t=q:w=1.2:g=2.5,acompressor=threshold=-16dB:ratio=3",
        "color_ass": "&H00FFD56E",  # steel-cyan
        "label": "NOMAD • STEVE",
    },
    "REED": {
        "voice": "hi-IN-MadhurNeural",
        "rate": "-9%",
        "pitch": "+2Hz",
        "fx": "lowpass=f=4800,aecho=0.8:0.5:26:0.15",
        "color_ass": "&H00FFAA80",  # soft slate-blue
        "label": "REED RICHARDS",
    },
    "FURY": {
        "voice": "hi-IN-MadhurNeural",
        "rate": "-1%",
        "pitch": "-13Hz",
        "fx": "highpass=f=140,equalizer=f=2200:t=q:w=1.6:g=3.2,acompressor=threshold=-15dB:ratio=4",
        "color_ass": "&H0048BFFF",  # amber
        "label": "NICK FURY",
    },
    "STRANGER": {
        "voice": "hi-IN-SwaraNeural",
        "rate": "-8%",
        "pitch": "-6Hz",
        "fx": "aecho=0.8:0.65:45:0.22,equalizer=f=300:t=q:w=1.4:g=2.0",
        "color_ass": "&H009978FF",  # crimson-rose
        "label": "MYSTERY VOICE",
    },
    "WANDA": {
        "voice": "hi-IN-SwaraNeural",
        "rate": "-9%",
        "pitch": "-4Hz",
        "fx": "aecho=0.8:0.6:55|110:0.22|0.12,equalizer=f=240:t=q:w=1.2:g=2.0",
        "color_ass": "&H007864FF",  # scarlet
        "label": "SCARLET WHISPER",
    },
    "SUSAN": {
        "voice": "hi-IN-SwaraNeural",
        "rate": "-6%",
        "pitch": "+0Hz",
        "fx": "equalizer=f=300:t=q:w=1.5:g=1.5",
        "color_ass": "&H00FFE6B0",
        "label": "SUSAN",
    },
}


def resolve_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise RuntimeError(
            "FFmpeg not found on PATH and imageio-ffmpeg is unavailable. "
            "Install FFmpeg or run: pip install imageio-ffmpeg"
        ) from exc


def probe_duration_sec(audio_path: Path, ffmpeg_exe: str) -> float:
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
                str(audio_path),
            ],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0 and res.stdout.strip():
            try:
                return float(res.stdout.strip())
            except ValueError:
                pass
    res = subprocess.run([ffmpeg_exe, "-i", str(audio_path)], capture_output=True, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", res.stderr)
    if not m:
        raise RuntimeError(f"Could not determine audio duration for {audio_path}")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def format_srt_ts(seconds: float) -> str:
    total_ms = max(0, int(round(seconds * 1000)))
    h = total_ms // 3_600_000
    m = (total_ms // 60_000) % 60
    s = (total_ms // 1000) % 60
    ms = total_ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def split_caption_chunks(text: str, max_words: int = 13) -> List[str]:
    clean = " ".join(text.split())
    if len(clean.split()) <= max_words:
        return [clean]
    parts = [p.strip() for p in re.split(r"(?<=[।?!.])\s+", clean) if p.strip()]
    chunks: List[str] = []
    cur = ""
    for part in parts:
        candidate = f"{cur} {part}".strip() if cur else part
        if cur and len(candidate.split()) > max_words:
            chunks.append(cur)
            cur = part
        else:
            cur = candidate
    if cur:
        chunks.append(cur)
    final: List[str] = []
    for ch in chunks:
        ws = ch.split()
        if len(ws) > max_words + 4:
            mid = len(ws) // 2
            final.append(" ".join(ws[:mid]))
            final.append(" ".join(ws[mid:]))
        else:
            final.append(ch)
    return final


def load_episode(episode_id: str) -> Dict[str, Any]:
    ep_path = EPISODES_DIR / f"{episode_id}.json"
    if not ep_path.exists():
        ep_path = Path(episode_id)
    if not ep_path.exists():
        raise FileNotFoundError(f"Episode manifest not found: {EPISODES_DIR / f'{episode_id}.json'}")
    data = json.loads(ep_path.read_text(encoding="utf-8"))
    if not data.get("scenes"):
        raise ValueError(f"Episode manifest {ep_path} has no scenes.")
    return data


def read_wav_f32(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def write_wav_s16(path: Path, sig: np.ndarray, sr: int = SR) -> None:
    pcm = (np.clip(sig, -0.98, 0.98) * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


async def synth_scene_edge_tts(
    text: str,
    voice: str,
    out_mp3: Path,
    rate: str,
    pitch: str,
) -> None:
    import edge_tts  # type: ignore

    attempts = [(voice, rate, pitch), (voice, "+0%", "+0Hz")]
    if voice.startswith("hi-IN-") and voice != "hi-IN-SwaraNeural":
        attempts.append(("hi-IN-SwaraNeural", "+0%", "+0Hz"))
    last_err: Exception | None = None
    for v, r, p in attempts:
        for retry in range(3):
            try:
                comm = edge_tts.Communicate(text, voice=v, rate=r, pitch=p)
                await comm.save(str(out_mp3))
                if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                    return
            except Exception as exc:
                last_err = exc
                await asyncio.sleep(1.5 * (retry + 1))
    raise RuntimeError(f"edge-tts failed for voice={voice}: {last_err}")


def synth_scene_kokoro(text: str, out_mp3: Path, ffmpeg_exe: str) -> None:
    model_path = os.getenv("KOKORO_MODEL_PATH", "models/kokoro-v1.0.onnx")
    voices_path = os.getenv("KOKORO_VOICES_PATH", "models/voices-v1.0.bin")
    voice_name = os.getenv("KOKORO_VOICE", "hm_omega")
    lang = os.getenv("KOKORO_LANG", "hi")
    if not (Path(model_path).exists() and Path(voices_path).exists()):
        raise RuntimeError(
            "kokoro-onnx fallback requested, but model files were not found "
            f"({model_path}, {voices_path})."
        )
    import soundfile as sf  # type: ignore
    from kokoro_onnx import Kokoro  # type: ignore

    kokoro = Kokoro(model_path, voices_path)
    samples, sample_rate = kokoro.create(text, voice=voice_name, speed=1.0, lang=lang)
    tmp_wav = out_mp3.with_suffix(".wav")
    sf.write(str(tmp_wav), samples, sample_rate)
    subprocess.run(
        [ffmpeg_exe, "-y", "-i", str(tmp_wav), "-c:a", "libmp3lame", "-q:a", "2", str(out_mp3)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    tmp_wav.unlink(missing_ok=True)


async def generate_episode_voice(
    episode_id: str,
    tts_engine: str = "edge",
    default_pause_sec: float = 0.36,
) -> Tuple[Path, Path, List[Dict[str, Any]]]:
    episode = load_episode(episode_id)
    ep_id = str(episode["id"])
    default_voice = str(episode.get("voice") or os.getenv("EDGE_TTS_VOICE", "hi-IN-MadhurNeural"))
    scenes = episode["scenes"]
    ffmpeg_exe = resolve_ffmpeg()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_mp3 = OUTPUT_DIR / f"{ep_id}.mp3"
    out_srt = OUTPUT_DIR / f"{ep_id}.srt"
    out_timings = OUTPUT_DIR / f"{ep_id}_timings.json"

    with tempfile.TemporaryDirectory(prefix=f"sw_vo_{ep_id}_") as tmp:
        tmp_dir = Path(tmp)
        voice_chunks: List[np.ndarray] = []
        srt_lines: List[str] = []
        timings: List[Dict[str, Any]] = []
        cursor = 0.0
        cue_idx = 1

        for idx, scene in enumerate(scenes):
            narration = str(scene.get("narration", "")).strip()
            if not narration:
                continue
            speaker = str(scene.get("speaker", "NARRATOR")).upper().strip()
            profile = CHARACTER_CAST.get(speaker, CHARACTER_CAST["NARRATOR"])
            voice = str(scene.get("voice") or profile["voice"] or default_voice)
            rate = str(scene.get("rate") or profile["rate"])
            pitch = str(scene.get("pitch") or profile["pitch"])
            fx_chain = str(profile.get("fx", ""))

            scene_mp3 = tmp_dir / f"scene_{idx:03d}.mp3"
            scene_wav = tmp_dir / f"scene_{idx:03d}.wav"

            used_engine = tts_engine
            if tts_engine == "kokoro":
                synth_scene_kokoro(narration, scene_mp3, ffmpeg_exe)
            else:
                try:
                    await synth_scene_edge_tts(narration, voice, scene_mp3, rate=rate, pitch=pitch)
                except Exception as edge_exc:
                    print(f"[WARN] edge-tts failed on scene {idx + 1} ({edge_exc}); trying kokoro-onnx...")
                    used_engine = "kokoro"
                    synth_scene_kokoro(narration, scene_mp3, ffmpeg_exe)

            af_parts = []
            if fx_chain:
                af_parts.append(fx_chain)
            af_parts.append("aresample=24000")
            subprocess.run(
                [
                    ffmpeg_exe,
                    "-y",
                    "-i",
                    str(scene_mp3),
                    "-af",
                    ",".join(af_parts),
                    "-ac",
                    "1",
                    "-ar",
                    str(SR),
                    "-c:a",
                    "pcm_s16le",
                    str(scene_wav),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

            speech = read_wav_f32(scene_wav)
            speech_dur = len(speech) / SR
            lead_sec = float(scene.get("lead_sec", 0.35 if scene.get("show_chapter_card") else (0.50 if idx == 0 else 0.14)))
            pause_sec = float(scene.get("pause_sec", 1.3 if idx == len(scenes) - 1 else (0.62 if speaker == "DOOM" else default_pause_sec)))
            total_scene_dur = lead_sec + speech_dur + pause_sec

            padded = np.zeros(int(round(total_scene_dur * SR)), dtype=np.float32)
            s_i0 = int(round(lead_sec * SR))
            s_i1 = min(len(padded), s_i0 + len(speech))
            padded[s_i0:s_i1] = speech[: s_i1 - s_i0] * 0.94
            voice_chunks.append(padded)

            speech_start = cursor + lead_sec
            speech_end = speech_start + speech_dur

            # Tight readable caption cues synced to actual speech start/end
            chunks = split_caption_chunks(narration, max_words=13)
            total_chars = sum(len(c) for c in chunks) or 1
            ch_cursor = speech_start
            sub_cues: List[Dict[str, Any]] = []
            for ci, ch in enumerate(chunks):
                ch_dur = speech_dur * (len(ch) / total_chars)
                ch_end = speech_end if ci == len(chunks) - 1 else min(speech_end, ch_cursor + ch_dur)
                prefix = f"[{profile['label']}] " if profile["label"] and ci == 0 else ""
                srt_lines.append(f"{cue_idx}\n{format_srt_ts(ch_cursor)} --> {format_srt_ts(ch_end)}\n{prefix}{ch}\n")
                sub_cues.append(
                    {
                        "start_sec": round(ch_cursor, 3),
                        "end_sec": round(ch_end, 3),
                        "text": ch,
                        "speaker": speaker,
                        "speaker_label": profile["label"] if ci == 0 else "",
                        "color_ass": profile["color_ass"],
                    }
                )
                cue_idx += 1
                ch_cursor = ch_end

            timings.append(
                {
                    "index": idx,
                    "speaker": speaker,
                    "speaker_label": profile["label"],
                    "start_sec": round(cursor, 3),
                    "speech_start_sec": round(speech_start, 3),
                    "speech_end_sec": round(speech_end, 3),
                    "duration_sec": round(total_scene_dur, 3),
                    "speech_duration_sec": round(speech_dur, 3),
                    "narration": narration,
                    "visual_prompt": scene.get("visual_prompt", ""),
                    "background_file": scene.get("background_file", ""),
                    "chapter_title": scene.get("chapter_title", ""),
                    "show_chapter_card": bool(scene.get("show_chapter_card", False)),
                    "mood": scene.get("mood", "dramatic"),
                    "music_cue": scene.get("music_cue", "dark_drone"),
                    "sfx": scene.get("sfx", "whoosh"),
                    "camera": scene.get("camera", ""),
                    "focus_crop": scene.get("focus_crop", ""),
                    "vfx": scene.get("vfx", "none"),
                    "hero_animate": bool(scene.get("hero_animate", False)),
                    "motion_prompt": scene.get("motion_prompt", ""),
                    "impact_flash": bool(scene.get("impact_flash", False)),
                    "particles": scene.get("particles", "embers"),
                    "cues": sub_cues,
                    "tts_engine": used_engine,
                }
            )
            cursor += total_scene_dur
            print(f"[{idx + 1}/{len(scenes)}] {speaker:8s} | {speech_dur:.2f}s | sfx={scene.get('sfx','whoosh')} | cue={scene.get('music_cue','dark_drone')}")

        if not voice_chunks:
            raise RuntimeError(f"No narration audio generated for episode {ep_id}")

        # Concatenate pure voice track
        voice_full = np.concatenate(voice_chunks)
        total_dur = len(voice_full) / SR

        # Build dynamic multi-layer film score + synced cinema SFX
        print("Synthesizing dynamic orchestral score & synced SFX bed...")
        score_bed = build_score_and_sfx_bed(timings, total_dur, sr=SR)

        # Smooth automatic sidechain ducking: drop score slightly whenever a character speaks
        win = max(1, int(0.08 * SR))
        abs_v = np.abs(voice_full)
        env = np.convolve(abs_v, np.ones(win, dtype=np.float32) / win, mode="same")
        duck = np.where(env > 0.015, 0.56, 1.0).astype(np.float32)
        duck = np.convolve(duck, np.ones(int(0.18 * SR), dtype=np.float32) / int(0.18 * SR), mode="same")
        mixed = np.clip(voice_full + score_bed * duck, -0.98, 0.98).astype(np.float32)

        raw_wav = tmp_dir / "master_raw.wav"
        write_wav_s16(raw_wav, mixed, SR)

        # Master to YouTube broadcast loudness (-14 LUFS) + slight stereo warmth
        subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-i",
                str(raw_wav),
                "-af",
                "loudnorm=I=-14:TP=-1.5:LRA=11",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "192k",
                "-ar",
                "44100",
                "-ac",
                "2",
                str(out_mp3),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    out_srt.write_text("\n".join(srt_lines), encoding="utf-8")
    out_timings.write_text(
        json.dumps(
            {
                "id": ep_id,
                "voice": default_voice,
                "total_duration_sec": round(cursor, 3),
                "director_cut": True,
                "scenes": timings,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Saved mastered movie audio: {out_mp3} ({cursor:.2f}s / {cursor/60:.2f} min)")
    print(f"Saved subtitles:            {out_srt} ({cue_idx - 1} cues)")
    print(f"Saved director timings:     {out_timings}")
    return out_mp3, out_srt, timings


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate multi-voice movie audio + score + SFX + SRT.")
    parser.add_argument("--episode", required=True, help="Episode ID under episodes/ (e.g. ep01).")
    parser.add_argument("--tts", choices=["edge", "kokoro"], default="edge")
    parser.add_argument("--pause", type=float, default=0.36)
    args = parser.parse_args()
    asyncio.run(generate_episode_voice(args.episode, tts_engine=args.tts, default_pause_sec=args.pause))
    return 0


if __name__ == "__main__":
    sys.exit(main())
