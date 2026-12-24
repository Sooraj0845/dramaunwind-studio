"""Render Anime / 3D-style video + zoompan motion + burned-in SRT captions using FFmpeg."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
EPISODES_DIR = ROOT / "episodes"
BG_DIR = ROOT / "assets" / "backgrounds"
OUTPUT_DIR = ROOT / "output"

MOOD_PALETTES: Dict[str, Tuple[Tuple[int, int, int], Tuple[int, int, int], Tuple[int, int, int]]] = {
    "epic": ((6, 12, 24), (16, 120, 110), (245, 195, 66)),
    "shock": ((18, 8, 22), (175, 58, 24), (255, 208, 70)),
    "tense": ((12, 6, 16), (125, 22, 46), (235, 95, 80)),
    "dramatic": ((8, 12, 28), (38, 72, 138), (248, 202, 72)),
    "somber": ((10, 14, 22), (46, 62, 84), (160, 190, 215)),
    "emotional": ((16, 10, 24), (132, 48, 88), (255, 155, 160)),
    "curious": ((10, 10, 28), (74, 48, 150), (110, 215, 255)),
    "excited": ((6, 16, 30), (22, 110, 185), (250, 204, 21)),
    "intense": ((20, 8, 14), (155, 42, 32), (255, 168, 48)),
    "cliffhanger": ((12, 6, 20), (145, 20, 62), (250, 200, 75)),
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


def resolve_dimensions(aspect_ratio: str) -> Tuple[int, int]:
    ratio = aspect_ratio.strip()
    if ratio == "9:16":
        return 1080, 1920
    if ratio == "16:9":
        return 1920, 1080
    raise ValueError(f"Unsupported aspect_ratio '{aspect_ratio}'. Use '9:16' or '16:9'.")


def detect_subtitle_font() -> str:
    if sys.platform.startswith("win"):
        return "Nirmala UI"
    return "Noto Sans Devanagari"


def generate_procedural_bg(
    width: int,
    height: int,
    seed_key: str,
    mood: str,
    out_png: Path,
) -> Path:
    """Create a dark cinematic anime/3D-style nebula & rim-light background with Pillow + NumPy."""
    seed = int(hashlib.md5(seed_key.encode("utf-8")).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    c_dark, c_mid, c_accent = MOOD_PALETTES.get(mood, MOOD_PALETTES["dramatic"])

    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    nx = xx / max(1, width - 1)
    ny = yy / max(1, height - 1)

    # Diagonal anime sky gradient
    grad = np.clip(0.65 * ny + 0.35 * nx, 0.0, 1.0)[..., None]
    base = np.array(c_dark, dtype=np.float32) * (1.0 - grad) + np.array(c_mid, dtype=np.float32) * (0.48 * grad)

    # Cosmic rift / rim glow orb positioned per scene seed
    cx = float(rng.uniform(0.28, 0.72))
    cy = float(rng.uniform(0.24, 0.56))
    dist = np.sqrt(((nx - cx) * 1.15) ** 2 + ((ny - cy) * 0.95) ** 2)
    orb = np.exp(-(dist ** 2) / 0.11)[..., None]
    base += np.array(c_accent, dtype=np.float32) * (0.34 * orb)

    # Subtle secondary emerald/blue rim mist
    cx2 = float(rng.uniform(0.15, 0.85))
    cy2 = float(rng.uniform(0.45, 0.85))
    dist2 = np.sqrt((nx - cx2) ** 2 + (ny - cy2) ** 2)
    mist = np.exp(-(dist2 ** 2) / 0.18)[..., None]
    base += np.array(c_mid, dtype=np.float32) * (0.42 * mist)

    # Dark atmospheric vignette
    vignette = 1.0 - 0.58 * np.clip(((nx - 0.5) * 1.25) ** 2 + ((ny - 0.48) * 1.25) ** 2, 0.0, 1.0)
    base *= vignette[..., None]

    # Subtle cinematic film grain
    base += rng.normal(0.0, 2.2, size=(height, width, 3)).astype(np.float32)
    img = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), mode="RGB")

    # Add anime speed-line rays, glowing embers, and geometric rift rings
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    ox, oy = int(cx * width), int(cy * height)
    ar, ag, ab = c_accent
    for r_idx in range(3):
        rad = int(min(width, height) * (0.14 + r_idx * 0.09))
        draw.ellipse([ox - rad, oy - rad, ox + rad, oy + rad], outline=(ar, ag, ab, 42 - r_idx * 10), width=3)

    for _ in range(18):
        angle = float(rng.uniform(0, 2 * math.pi))
        r0 = int(min(width, height) * float(rng.uniform(0.08, 0.25)))
        r1 = int(max(width, height) * 0.95)
        x0 = ox + int(math.cos(angle) * r0)
        y0 = oy + int(math.sin(angle) * r0)
        x1 = ox + int(math.cos(angle) * r1)
        y1 = oy + int(math.sin(angle) * r1)
        draw.line([(x0, y0), (x1, y1)], fill=(ar, ag, ab, 24), width=2)

    # Silhouetted horizon ridges (gives crisp depth for parallax zoompan)
    ridge_pts = [(0, height)]
    steps = 12
    for si in range(steps + 1):
        rx = int(width * si / steps)
        ry = int(height * float(rng.uniform(0.68, 0.84)))
        ridge_pts.append((rx, ry))
    ridge_pts.append((width, height))
    draw.polygon(ridge_pts, fill=(4, 7, 14, 210))

    # Glowing cosmic embers
    for _ in range(65):
        ex = int(rng.uniform(0, width))
        ey = int(rng.uniform(0, height * 0.86))
        er = int(rng.integers(1, 5))
        ea = int(rng.integers(70, 190))
        draw.ellipse([ex - er, ey - er, ex + er, ey + er], fill=(ar, ag, ab, ea))

    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=0.8))
    combined = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    out_png.parent.mkdir(parents=True, exist_ok=True)
    combined.save(out_png, quality=92)
    return out_png


def escape_ffmpeg_filter_path(path: Path) -> str:
    s = path.resolve().as_posix()
    return s.replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def render_episode_video(
    episode_id: str,
    aspect_ratio_override: str | None = None,
    fps: int = 30,
) -> Path:
    ep_path = EPISODES_DIR / f"{episode_id}.json"
    if not ep_path.exists():
        ep_path = Path(episode_id)
    episode = json.loads(ep_path.read_text(encoding="utf-8"))
    ep_id = str(episode["id"])
    aspect_ratio = aspect_ratio_override or str(episode.get("aspect_ratio", "16:9"))
    width, height = resolve_dimensions(aspect_ratio)

    mp3_path = OUTPUT_DIR / f"{ep_id}.mp3"
    srt_path = OUTPUT_DIR / f"{ep_id}.srt"
    timings_path = OUTPUT_DIR / f"{ep_id}_timings.json"
    out_mp4 = OUTPUT_DIR / f"{ep_id}.mp4"

    if not mp3_path.exists():
        raise FileNotFoundError(f"Missing voiceover audio: {mp3_path}. Run generate_voice.py first.")
    if not srt_path.exists():
        raise FileNotFoundError(f"Missing subtitles file: {srt_path}. Run generate_voice.py first.")

    ffmpeg_exe = resolve_ffmpeg()
    audio_dur = probe_duration_sec(mp3_path, ffmpeg_exe)
    print(f"Audio duration: {audio_dur:.2f}s | Target: {width}x{height} ({aspect_ratio})")

    scene_timings: List[Dict[str, Any]] = []
    if timings_path.exists():
        t_data = json.loads(timings_path.read_text(encoding="utf-8"))
        scene_timings = list(t_data.get("scenes", []))
    if not scene_timings:
        raw_scenes = episode.get("scenes", [])
        per = audio_dur / max(1, len(raw_scenes))
        scene_timings = [
            {
                "index": i,
                "duration_sec": per,
                "background_file": sc.get("background_file", ""),
                "visual_prompt": sc.get("visual_prompt", ""),
                "mood": sc.get("mood", "dramatic"),
            }
            for i, sc in enumerate(raw_scenes)
        ]

    # Pre-scale headroom for smooth zoompan without edge clipping
    zp_w = int(round(width * 1.10 / 2) * 2)
    zp_h = int(round(height * 1.10 / 2) * 2)

    with tempfile.TemporaryDirectory(prefix=f"sw_vid_{ep_id}_") as tmp:
        tmp_dir = Path(tmp)
        seg_files: List[Path] = []
        for i, sc in enumerate(scene_timings):
            dur = max(0.8, float(sc.get("duration_sec", 4.0)))
            frames = max(1, int(round(dur * fps)))
            bg_name = str(sc.get("background_file") or "").strip()
            bg_path = (BG_DIR / bg_name) if bg_name else None
            seg_mp4 = tmp_dir / f"seg_{i:03d}.mp4"

            is_video_loop = bool(
                bg_path and bg_path.exists() and bg_path.suffix.lower() in (".mp4", ".mov", ".webm", ".mkv")
            )
            if is_video_loop and bg_path is not None:
                vf = (
                    f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                    f"crop={width}:{height},fps={fps},format=yuv420p"
                )
                cmd = [
                    ffmpeg_exe,
                    "-y",
                    "-stream_loop",
                    "-1",
                    "-i",
                    str(bg_path),
                    "-t",
                    f"{dur:.3f}",
                    "-vf",
                    vf,
                    "-an",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "22",
                    str(seg_mp4),
                ]
            else:
                if bg_path and bg_path.exists():
                    img_src = bg_path
                else:
                    seed_key = f"{ep_id}_{i}_{sc.get('visual_prompt', '')}"
                    img_src = generate_procedural_bg(
                        zp_w,
                        zp_h,
                        seed_key=seed_key,
                        mood=str(sc.get("mood", "dramatic")),
                        out_png=tmp_dir / f"bg_{i:03d}.png",
                    )
                mode = i % 4
                if mode == 0:
                    zp = f"zoompan=z='min(zoom+0.0005,1.10)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps}"
                elif mode == 1:
                    zp = f"zoompan=z='if(eq(on,1),1.10,max(1.0,zoom-0.0005))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps}"
                elif mode == 2:
                    zp = f"zoompan=z='1.08':x='(iw-iw/zoom)*on/{frames}':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps}"
                else:
                    zp = f"zoompan=z='1.08':x='(iw-iw/zoom)*(1-on/{frames})':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps}"
                fade_out = max(0.2, dur - 0.28)
                vf = (
                    f"scale={zp_w}:{zp_h}:force_original_aspect_ratio=increase,crop={zp_w}:{zp_h},"
                    f"{zp},fade=t=in:st=0:d=0.22,fade=t=out:st={fade_out:.3f}:d=0.26,format=yuv420p"
                )
                cmd = [
                    ffmpeg_exe,
                    "-y",
                    "-loop",
                    "1",
                    "-i",
                    str(img_src),
                    "-t",
                    f"{dur:.3f}",
                    "-vf",
                    vf,
                    "-an",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "22",
                    str(seg_mp4),
                ]
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            seg_files.append(seg_mp4)
            if (i + 1) % 10 == 0 or i + 1 == len(scene_timings):
                print(f"Rendered scene {i + 1}/{len(scene_timings)}")

        concat_txt = tmp_dir / "concat.txt"
        concat_txt.write_text("\n".join(f"file '{s.as_posix()}'" for s in seg_files), encoding="utf-8")
        vis_mp4 = tmp_dir / "visual.mp4"
        subprocess.run(
            [ffmpeg_exe, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(vis_mp4)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        # Readable bottom captions adapted to 9:16 Shorts vs 16:9 Landscape
        font_name = detect_subtitle_font()
        if width < height:  # 9:16 Shorts (keep clear of mobile bottom UI overlay)
            font_size = 16
            margin_v = 78
            margin_lr = 24
            box_y = int(height * 0.72)
            box_h = int(height * 0.28)
        else:  # 16:9 Landscape
            font_size = 20
            margin_v = 26
            margin_lr = 36
            box_y = int(height * 0.78)
            box_h = int(height * 0.22)

        srt_esc = escape_ffmpeg_filter_path(srt_path)
        force_style = (
            f"FontName={font_name},FontSize={font_size},Bold=1,"
            f"PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BackColour=&H96000000,"
            f"BorderStyle=1,Outline=2.5,Shadow=1.5,Alignment=2,"
            f"MarginV={margin_v},MarginL={margin_lr},MarginR={margin_lr}"
        )
        vf_final = (
            f"drawbox=x=0:y={box_y}:w={width}:h={box_h}:color=black@0.42:t=fill,"
            f"subtitles='{srt_esc}':force_style='{force_style}',format=yuv420p"
        )
        subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-i",
                str(vis_mp4),
                "-i",
                str(mp3_path),
                "-vf",
                vf_final,
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-preset",
                "fast",
                "-crf",
                "22",
                "-movflags",
                "+faststart",
                "-shortest",
                str(out_mp4),
            ],
            check=True,
        )

    size_mb = out_mp4.stat().st_size / (1024 * 1024)
    print(f"Rendered final video: {out_mp4} ({size_mb:.2f} MB)")
    return out_mp4


def main() -> int:
    parser = argparse.ArgumentParser(description="Render episode MP4 with zoompan motion and burned-in SRT.")
    parser.add_argument("--episode", required=True, help="Episode ID under episodes/ (e.g. ep01) or JSON path.")
    parser.add_argument("--aspect-ratio", choices=["9:16", "16:9"], default=None, help="Optional override.")
    parser.add_argument("--fps", type=int, default=30, help="Frames per second (default: 30).")
    args = parser.parse_args()
    render_episode_video(args.episode, aspect_ratio_override=args.aspect_ratio, fps=args.fps)
    return 0


if __name__ == "__main__":
    sys.exit(main())
