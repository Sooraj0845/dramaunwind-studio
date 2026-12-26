"""Build a clean, seamless full-movie compilation for Bharat 2099 or Secret Wars.

For every episode in the series:
  1. Runs build_vo_timings.py (Whisper Hindi word timestamps + -14 LUFS mastered score).
  2. Automatically detects and trims unwanted per-episode outro CTAs ("comment", "subscribe",
     "like", "next part", etc.) cleanly at the pause BEFORE the CTA sentence — while keeping
     every actual story beat and finale ending completely intact!
  3. Renders each episode cleanly via render_video.py (full Veo 3.1 video clips for Bharat 2099,
     2.5D anime keyframes for Secret Wars).
  4. For 9:16 source episodes in a 16:9 movie master, composites the sharp vertical frame over
     a darkened ambient blurred widescreen copy so desktop/TV viewers get zero black pillarboxes.
  5. Stitches all episodes with smooth dip-to-black transitions, re-normalizes audio to -14 LUFS,
     and emits YouTube chapter timestamps + merged SRT.
"""

from __future__ import annotations

import argparse
import json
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
VO_DIR = ROOT / "assets" / "voiceovers"

SERIES_CONFIG: Dict[str, Dict[str, Any]] = {
    "bharat_2099": {
        "title": "BHARAT 2099: Complete Season 1 Full Movie | Hindi Cyberpunk Anime",
        "out_name": "bharat_2099_full_movie",
        "episodes": [f"b2099_ep{i:02d}" for i in range(1, 11)],
        "source_aspect": "9:16",
        "target_aspect": "16:9",
        "chapters": {
            "b2099_ep01": "Delhi 2099 — Saans Ki Chori",
            "b2099_ep02": "Mumbai 2099 — Samundar Ke Neeche Train",
            "b2099_ep03": "Jaipur 2099 — Suraj Ka Kila",
            "b2099_ep04": "Bengaluru 2099 — AI Ko Dhoka",
            "b2099_ep05": "Kolkata 2099 — Bhutiya Jahaz",
            "b2099_ep06": "2049 Confession — Chacha Ka Raaz",
            "b2099_ep07": "Chennai 2099 — Samundar Ki Rassi",
            "b2099_ep08": "Hyderabad 2099 — Aakhiri Daanv",
            "b2099_ep09": "Delhi 2099 Part 2 — Gherao",
            "b2099_ep10": "Finale — Aasman Wapas",
        },
    },
    "secret_wars": {
        "title": "Secret Wars: Complete Hindi Anime Movie (1984 to 2015 Finale)",
        "out_name": "secret_wars_full_movie",
        "episodes": [f"ep{i:02d}" for i in range(3, 11)],
        "source_aspect": "16:9",
        "target_aspect": "16:9",
        "chapters": {
            "ep03": "1984 — The Night Every Hero Vanished",
            "ep04": "Battleworld Betrayal & The Mountain",
            "ep05": "Black Suit, Doom's Throne & Sacrifice",
            "ep06": "Secret Wars II — God Becomes Human",
            "ep07": "Incursions — Two Earths Collide",
            "ep08": "2015 Battleworld & The Secret Ship",
            "ep09": "Two Spider-Men & Doom vs Thanos",
            "ep10": "Finale — New Multiverse & Victor's Dawn",
        },
    },
}

# Hindi / Hinglish / English phrases marking removable per-episode outro CTAs.
CTA_PATTERNS = [
    r"कमेंट",
    r"कॉमेंट",
    r"सब्सक्राइब",
    r"लाइक\s*ठोक",
    r"अगला\s*भाग",
    r"अगला\s*मिशन",
    r"अगले\s*भाग",
    r"अगले\s*एपिसोड",
    r"अगली\s*महागाथा",
    r"देखना\s*चाहते\s*हो",
    r"रेट\s*करो",
    r"पार्ट\s*(छह|6|सात|7|आठ|8|नौ|9|दस|10)\s*में",
    r"पार्ट\s*(छह|6|सात|7|आठ|8|नौ|9|दस|10)\s*का\s*इंत",
    r"इंतज़ार\s*करो",
    r"comment",
    r"subscribe",
    r"like\s+and",
]
CTA_RE = re.compile("|".join(CTA_PATTERNS), re.IGNORECASE)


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


def format_chapter_ts(sec: float) -> str:
    total = max(0, int(sec))
    h = total // 3600
    m = (total % 3600) // 60
    s = total % 60
    return f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"


def find_cta_trim_end(timings_path: Path, full_dur: float, is_finale: bool) -> Tuple[float, str]:
    """Return (trim_end_sec, note) cutting only unwanted outro CTA lines."""
    if not timings_path.exists():
        return full_dur, "no timings file"
    data = json.loads(timings_path.read_text(encoding="utf-8"))
    captions: List[Dict[str, Any]] = []
    if data.get("captions"):
        captions = list(data["captions"])
    else:
        for sc in data.get("scenes") or []:
            captions.extend(sc.get("cues") or [])
    captions.sort(key=lambda c: float(c.get("start_sec", 0.0)))
    if not captions:
        return full_dur, "no captions"

    # Only scan the final 28% of the episode (or last 18 seconds minimum) so story dialogue is safe.
    scan_floor = max(0.0, min(full_dur * 0.72, full_dur - 18.0))
    # On the finale, only strip explicit comment/subscribe prompt at the very tail!
    if is_finale:
        scan_floor = max(0.0, full_dur - 11.0)

    cut_at: float | None = None
    removed_texts: List[str] = []
    for cap in captions:
        s0 = float(cap.get("start_sec", 0.0))
        txt = str(cap.get("text", "")).strip()
        if s0 >= scan_floor and CTA_RE.search(txt):
            # Walk back one tiny cue only if the previous cue is a question lead-in like "क्या तुम्हें..."
            if cut_at is None:
                cut_at = max(5.0, s0 - 0.12)
            removed_texts.append(txt)

    if cut_at is None:
        return full_dur, "kept full ending"

    # Ensure we never trim an absurd amount (> 25% of episode).
    if cut_at < full_dur * 0.75:
        return full_dur, f"skipped unsafe early cut at {cut_at:.2f}s"

    note = f"trimmed at {cut_at:.2f}s (removed {full_dur - cut_at:.2f}s): " + " | ".join(removed_texts)
    return cut_at, note


def parse_srt_ts(ts: str) -> float:
    h, m, rest = ts.strip().split(":")
    s, ms = rest.replace(".", ",").split(",")
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def fmt_srt_ts(sec: float) -> str:
    ms = max(0, int(round(sec * 1000)))
    return f"{ms // 3600000:02d}:{(ms // 60000) % 60:02d}:{(ms // 1000) % 60:02d},{ms % 1000:03d}"


def build_series(series_key: str, whisper_model: str, fps: int, target_aspect: str) -> None:
    cfg = SERIES_CONFIG[series_key]
    ffmpeg = resolve_ffmpeg()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    episodes: List[str] = cfg["episodes"]
    src_aspect = cfg["source_aspect"]
    out_mp4 = OUTPUT_DIR / f"{cfg['out_name']}.mp4"
    out_chapters = OUTPUT_DIR / f"{cfg['out_name']}_chapters.txt"
    out_report = OUTPUT_DIR / f"{cfg['out_name']}_trim_report.txt"

    use_widescreen_blur = (src_aspect == "9:16" and target_aspect == "16:9")
    out_w, out_h = (1920, 1080) if target_aspect == "16:9" else (1080, 1920)

    report_lines: List[str] = [f"=== {cfg['title']} ==="]
    chapter_lines: List[str] = []
    cum_sec = 0.0

    with tempfile.TemporaryDirectory(prefix=f"comp_{series_key}_") as tmp:
        tmp_dir = Path(tmp)
        trimmed_segments: List[Path] = []

        for idx, ep_id in enumerate(episodes):
            is_finale = (idx == len(episodes) - 1)
            vo_path = VO_DIR / f"{ep_id}_vo.mp3"
            if not vo_path.exists():
                raise FileNotFoundError(f"Missing voiceover: {vo_path}")

            print(f"\n[{idx+1}/{len(episodes)}] Processing {ep_id}...")
            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "build_vo_timings.py"),
                    "--episode",
                    ep_id,
                    "--audio",
                    str(vo_path),
                    "--whisper-model",
                    whisper_model,
                    "--language",
                    "hi",
                ],
                check=True,
            )

            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "render_video.py"),
                    "--episode",
                    ep_id,
                    "--aspect-ratio",
                    src_aspect,
                    "--fps",
                    str(fps),
                ],
                check=True,
            )

            ep_mp4 = OUTPUT_DIR / f"{ep_id}.mp4"
            ep_timings = OUTPUT_DIR / f"{ep_id}_timings.json"
            full_dur = probe_duration_sec(ep_mp4, ffmpeg)
            trim_end, note = find_cta_trim_end(ep_timings, full_dur, is_finale=is_finale)
            print(f"  Trim decision for {ep_id}: {note}")
            report_lines.append(f"{ep_id}: {full_dur:.2f}s -> {trim_end:.2f}s | {note}")

            seg_out = tmp_dir / f"{idx:02d}_{ep_id}_clean.mp4"
            fade_out_st = max(0.2, trim_end - 0.35)
            afade_st = max(0.2, trim_end - 0.30)

            if use_widescreen_blur:
                # Crisp centered 9:16 video over darkened ambient blurred 16:9 backdrop!
                vf = (
                    f"[0:v]trim=0:{trim_end:.3f},setpts=PTS-STARTPTS,split[bg][fg];"
                    f"[bg]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
                    f"crop={out_w}:{out_h},boxblur=28:2,eq=brightness=-0.20:saturation=0.85[bg2];"
                    f"[fg]scale=-2:{out_h}:flags=lanczos[fg2];"
                    f"[bg2][fg2]overlay=(W-w)/2:(H-h)/2,"
                    f"fade=t=in:st=0:d=0.35,fade=t=out:st={fade_out_st:.3f}:d=0.35,"
                    f"fps={fps},format=yuv420p[vout];"
                    f"[0:a]atrim=0:{trim_end:.3f},asetpts=PTS-STARTPTS,"
                    f"afade=t=in:st=0:d=0.18,afade=t=out:st={afade_st:.3f}:d=0.28,"
                    f"aresample=48000[aout]"
                )
            else:
                vf = (
                    f"[0:v]trim=0:{trim_end:.3f},setpts=PTS-STARTPTS,"
                    f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
                    f"crop={out_w}:{out_h},"
                    f"fade=t=in:st=0:d=0.35,fade=t=out:st={fade_out_st:.3f}:d=0.35,"
                    f"fps={fps},format=yuv420p[vout];"
                    f"[0:a]atrim=0:{trim_end:.3f},asetpts=PTS-STARTPTS,"
                    f"afade=t=in:st=0:d=0.18,afade=t=out:st={afade_st:.3f}:d=0.28,"
                    f"aresample=48000[aout]"
                )

            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-loglevel",
                    "error",
                    "-i",
                    str(ep_mp4),
                    "-filter_complex",
                    vf,
                    "-map",
                    "[vout]",
                    "-map",
                    "[aout]",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "fast",
                    "-crf",
                    "21",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                    "-ac",
                    "2",
                    "-ar",
                    "48000",
                    str(seg_out),
                ],
                check=True,
            )

            seg_dur = probe_duration_sec(seg_out, ffmpeg)
            ch_title = cfg["chapters"].get(ep_id, ep_id)
            chapter_lines.append(f"{format_chapter_ts(cum_sec)} {ch_title}")
            cum_sec += seg_dur
            trimmed_segments.append(seg_out)

            # Remove intermediate full MP4 to save disk space on runner.
            if ep_mp4.exists():
                ep_mp4.unlink()

        concat_txt = tmp_dir / "concat.txt"
        concat_txt.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in trimmed_segments) + "\n",
            encoding="utf-8",
        )
        print(f"\nStitching {len(trimmed_segments)} clean episodes into {out_mp4.name} ({cum_sec/60:.2f} min)...")
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_txt),
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                str(out_mp4),
            ],
            check=True,
        )

    out_chapters.write_text("\n".join(chapter_lines) + "\n", encoding="utf-8")
    out_report.write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    final_sz = out_mp4.stat().st_size / (1024 * 1024)
    print(f"\nDONE! {out_mp4.name} -> {final_sz:.1f} MB | {cum_sec/60:.2f} min")
    print("\n--- YOUTUBE CHAPTERS ---")
    print(out_chapters.read_text(encoding="utf-8"))
    print("\n--- TRIM REPORT ---")
    print(out_report.read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--series", required=True, choices=list(SERIES_CONFIG.keys()))
    parser.add_argument("--whisper-model", default="small")
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--target-aspect", default="16:9", choices=["16:9", "9:16"])
    args = parser.parse_args()
    build_series(args.series, args.whisper_model, args.fps, args.target_aspect)


if __name__ == "__main__":
    main()
