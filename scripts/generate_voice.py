"""Generate free Hindi/English voiceover MP3 + synchronized SRT captions for Secret Wars episodes.

Primary engine: edge-tts (zero model download, fast on CPU/GitHub Actions runners).
Optional fallback: kokoro-onnx (used if --tts kokoro or edge-tts fails and kokoro_onnx is installed).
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
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
EPISODES_DIR = ROOT / "episodes"
OUTPUT_DIR = ROOT / "output"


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
    # Fallback using ffmpeg -i stderr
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


def split_caption_chunks(text: str, max_words: int = 16) -> List[str]:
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
        if len(ws) > max_words + 6:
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


async def synth_scene_edge_tts(
    text: str,
    voice: str,
    out_mp3: Path,
    rate: str = "-4%",
    pitch: str = "-5Hz",
) -> None:
    import edge_tts  # type: ignore

    attempts = [
        (voice, rate, pitch),
        (voice, "+0%", "+0Hz"),
    ]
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
            f"({model_path}, {voices_path}). Set KOKORO_MODEL_PATH / KOKORO_VOICES_PATH."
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
    pause_sec: float = 0.42,
) -> Tuple[Path, Path, List[Dict[str, Any]]]:
    episode = load_episode(episode_id)
    ep_id = str(episode["id"])
    voice = str(episode.get("voice") or os.getenv("EDGE_TTS_VOICE", "hi-IN-MadhurNeural"))
    rate = str(episode.get("voice_rate", "-4%"))
    pitch = str(episode.get("voice_pitch", "-5Hz"))
    scenes = episode["scenes"]
    ffmpeg_exe = resolve_ffmpeg()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_mp3 = OUTPUT_DIR / f"{ep_id}.mp3"
    out_srt = OUTPUT_DIR / f"{ep_id}.srt"
    out_timings = OUTPUT_DIR / f"{ep_id}_timings.json"

    with tempfile.TemporaryDirectory(prefix=f"sw_vo_{ep_id}_") as tmp:
        tmp_dir = Path(tmp)
        wav_segments: List[Path] = []
        srt_lines: List[str] = []
        timings: List[Dict[str, Any]] = []
        cursor = 0.0
        cue_idx = 1

        # Create short silence separator WAV for clean theatrical pacing
        pause_wav = tmp_dir / "pause.wav"
        subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=24000:cl=mono",
                "-t",
                f"{pause_sec:.3f}",
                "-c:a",
                "pcm_s16le",
                str(pause_wav),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        for idx, scene in enumerate(scenes):
            narration = str(scene.get("narration", "")).strip()
            if not narration:
                continue
            scene_mp3 = tmp_dir / f"scene_{idx:03d}.mp3"
            scene_wav = tmp_dir / f"scene_{idx:03d}.wav"

            used_engine = tts_engine
            if tts_engine == "kokoro":
                synth_scene_kokoro(narration, scene_mp3, ffmpeg_exe)
            else:
                try:
                    await synth_scene_edge_tts(narration, voice, scene_mp3, rate=rate, pitch=pitch)
                except Exception as edge_exc:
                    print(f"[WARN] edge-tts failed on scene {idx + 1} ({edge_exc}); trying kokoro-onnx fallback...")
                    used_engine = "kokoro"
                    synth_scene_kokoro(narration, scene_mp3, ffmpeg_exe)

            subprocess.run(
                [
                    ffmpeg_exe,
                    "-y",
                    "-i",
                    str(scene_mp3),
                    "-ac",
                    "1",
                    "-ar",
                    "24000",
                    "-c:a",
                    "pcm_s16le",
                    str(scene_wav),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            dur = probe_duration_sec(scene_wav, ffmpeg_exe)
            start_sec = cursor
            end_sec = start_sec + dur

            # Split long Hindi lines into readable SRT chunks timed proportionally
            chunks = split_caption_chunks(narration, max_words=16)
            total_chars = sum(len(c) for c in chunks) or 1
            chunk_cursor = start_sec
            for ci, ch in enumerate(chunks):
                ch_dur = dur * (len(ch) / total_chars)
                ch_end = end_sec if ci == len(chunks) - 1 else min(end_sec, chunk_cursor + ch_dur)
                srt_lines.append(f"{cue_idx}\n{format_srt_ts(chunk_cursor)} --> {format_srt_ts(ch_end)}\n{ch}\n")
                cue_idx += 1
                chunk_cursor = ch_end

            timings.append(
                {
                    "index": idx,
                    "start_sec": round(start_sec, 3),
                    "duration_sec": round(dur + pause_sec, 3),
                    "speech_duration_sec": round(dur, 3),
                    "narration": narration,
                    "visual_prompt": scene.get("visual_prompt", ""),
                    "background_file": scene.get("background_file", ""),
                    "chapter_title": scene.get("chapter_title", ""),
                    "mood": scene.get("mood", "dramatic"),
                    "tts_engine": used_engine,
                }
            )
            wav_segments.append(scene_wav)
            wav_segments.append(pause_wav)
            cursor = end_sec + pause_sec
            print(f"[{idx + 1}/{len(scenes)}] Synthesized {dur:.2f}s ({used_engine})")

        if not wav_segments:
            raise RuntimeError(f"No narration audio generated for episode {ep_id}")

        concat_txt = tmp_dir / "concat.txt"
        concat_txt.write_text(
            "\n".join(f"file '{w.as_posix()}'" for w in wav_segments),
            encoding="utf-8",
        )
        merged_wav = tmp_dir / "merged.wav"
        subprocess.run(
            [ffmpeg_exe, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(merged_wav)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-i",
                str(merged_wav),
                "-af",
                "loudnorm=I=-15:TP=-1.5:LRA=11",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "192k",
                "-ar",
                "44100",
                str(out_mp3),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    out_srt.write_text("\n".join(srt_lines), encoding="utf-8")
    out_timings.write_text(
        json.dumps(
            {"id": ep_id, "voice": voice, "total_duration_sec": round(cursor, 3), "scenes": timings},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Saved voiceover: {out_mp3} ({cursor:.2f}s)")
    print(f"Saved subtitles: {out_srt} ({cue_idx - 1} cues)")
    print(f"Saved timings:   {out_timings}")
    return out_mp3, out_srt, timings


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate MP3 voiceover + synced SRT captions for an episode.")
    parser.add_argument("--episode", required=True, help="Episode ID under episodes/ (e.g. ep01) or JSON path.")
    parser.add_argument("--tts", choices=["edge", "kokoro"], default="edge", help="Primary TTS engine (default: edge).")
    parser.add_argument("--pause", type=float, default=0.42, help="Pause in seconds between scenes.")
    args = parser.parse_args()
    asyncio.run(generate_episode_voice(args.episode, tts_engine=args.tts, pause_sec=args.pause))
    return 0


if __name__ == "__main__":
    sys.exit(main())
