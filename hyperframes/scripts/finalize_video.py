"""FFmpeg finalizer: mix uploaded VO + subtle dark cinema score/SFX & master to -14 LUFS."""

from __future__ import annotations

import argparse
import math
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

SR = 44100


def probe_duration(path: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(r.stdout.strip())


def build_score_bed(duration: float, out_wav: Path) -> None:
    n = max(1, int(round(duration * SR)))
    t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float32)
    drone = (
        0.38 * np.sin(2 * math.pi * 36.71 * t)
        + 0.24 * np.sin(2 * math.pi * 55.0 * t)
        + 0.14 * np.sin(2 * math.pi * 110.0 * t) * (0.65 + 0.35 * np.sin(2 * math.pi * 0.17 * t))
    ).astype(np.float32)
    env = np.full(n, 0.08, dtype=np.float32)
    for s0, s1, g in [
        (0.0, 11.5, 0.16), (29.0, 38.0, 0.04), (53.5, 72.0, 0.18),
        (77.5, 105.0, 0.13), (105.0, 110.5, 0.04), (110.5, 137.0, 0.12),
        (146.5, 162.0, 0.20), (162.0, 169.5, 0.05), (169.5, 179.0, 0.03), (194.5, duration, 0.16),
    ]:
        i0, i1 = max(0, int(s0 * SR)), min(n, int(s1 * SR))
        if i1 > i0:
            env[i0:i1] = g
    bed = drone * env

    for ts, amp in [(1.3, 0.45), (7.6, 0.34), (54.0, 0.48), (84.0, 0.34), (114.2, 0.34),
                    (137.2, 0.36), (152.0, 0.38), (158.0, 0.34), (169.6, 0.48), (180.4, 0.32), (194.6, 0.36)]:
        i0 = int(ts * SR)
        ln = min(int(1.6 * SR), n - i0)
        if ln > 0:
            tt = np.linspace(0, ln / SR, ln, endpoint=False, dtype=np.float32)
            bed[i0:i0 + ln] += np.sin(2 * math.pi * (128 * np.exp(-3.8 * tt) + 33) * tt) * np.exp(-2.2 * tt) * amp

    pcm = (np.clip(bed, -0.92, 0.92) * 32767).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


def main() -> int:
    parser = argparse.ArgumentParser(description="FFmpeg finalize HyperFrames MP4 with VO + score/SFX.")
    parser.add_argument("--video", required=True)
    parser.add_argument("--audio", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    vid, vo, out = Path(args.video), Path(args.audio), Path(args.out)
    dur = probe_duration(vo)
    bed = out.with_suffix(".score.wav")
    out.parent.mkdir(parents=True, exist_ok=True)

    build_score_bed(dur, bed)
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", str(vid),
            "-i", str(vo),
            "-i", str(bed),
            "-filter_complex",
            (
                "[1:a]aresample=44100,volume=1.0[vo];"
                "[2:a]aresample=44100,volume=0.80[bed];"
                "[vo][bed]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
            ),
            "-map", "0:v", "-map", "[aout]",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k", "-ac", "2",
            "-movflags", "+faststart", "-shortest",
            str(out),
        ],
        check=True,
    )
    bed.unlink(missing_ok=True)
    print(f"FINALIZED: {out} ({out.stat().st_size / (1024 * 1024):.2f} MB)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
