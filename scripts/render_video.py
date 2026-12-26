"""Movie-director Anime Video Renderer (FFmpeg + Pillow + NumPy).

Features:
- Uses real illustrated anime character panels from assets/backgrounds/ when present
  (or sleek multi-layer atmospheric anime fallback backgrounds when absent).
- Anamorphic 2.39:1 cinema letterbox framing inside 1920x1080 (disabled automatically for 9:16 Shorts).
- Dynamic camera choreography: zoom_in, zoom_out, pan_left, pan_right, punch_shake, dutch_drift.
- Anime impact flash cuts on dramatic hits & booms.
- Animated drifting particle layers (embers, ash, snow, speed_lines) baked smoothly into scenes.
- Slam-in Hindi anime chapter title cards + character-colored ASS subtitles with speaker badges!
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
EPISODES_DIR = ROOT / "episodes"
BG_DIR = ROOT / "assets" / "backgrounds"
OUTPUT_DIR = ROOT / "output"

MOOD_PALETTES: Dict[str, Tuple[Tuple[int, int, int], Tuple[int, int, int], Tuple[int, int, int]]] = {
    "epic": ((6, 12, 24), (16, 120, 110), (245, 195, 66)),
    "ominous": ((4, 8, 16), (16, 78, 62), (105, 240, 174)),
    "shock": ((18, 8, 22), (175, 58, 24), (255, 208, 70)),
    "tense": ((12, 6, 16), (125, 22, 46), (235, 95, 80)),
    "rage": ((24, 6, 8), (185, 24, 24), (255, 160, 40)),
    "dramatic": ((8, 12, 28), (38, 72, 138), (248, 202, 72)),
    "heroic": ((8, 18, 36), (24, 98, 168), (120, 220, 255)),
    "whisper": ((8, 10, 20), (42, 48, 78), (180, 195, 230)),
    "heartbreak": ((14, 10, 24), (92, 38, 72), (240, 130, 155)),
    "somber": ((10, 14, 22), (46, 62, 84), (160, 190, 215)),
    "battle": ((18, 8, 10), (150, 38, 28), (255, 190, 60)),
    "twist": ((12, 6, 26), (100, 28, 130), (255, 210, 75)),
    "cliffhanger": ((12, 6, 20), (145, 20, 62), (250, 200, 75)),
}

MOOD_TINT: Dict[str, Tuple[int, int, int, int]] = {
    "ominous": (16, 185, 129, 20),
    "rage": (225, 29, 72, 24),
    "heartbreak": (99, 102, 241, 20),
    "heroic": (56, 189, 248, 18),
    "battle": (249, 115, 22, 22),
    "cliffhanger": (245, 190, 40, 18),
    "whisper": (15, 23, 42, 36),
}


def resolve_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise RuntimeError("FFmpeg not found and imageio-ffmpeg is unavailable.") from exc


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
    if aspect_ratio.strip() == "9:16":
        return 1080, 1920
    if aspect_ratio.strip() == "16:9":
        return 1920, 1080
    raise ValueError(f"Unsupported aspect_ratio '{aspect_ratio}'.")


def detect_subtitle_font() -> str:
    return "Nirmala UI" if sys.platform.startswith("win") else "Noto Sans Devanagari"


def ass_ts(sec: float) -> str:
    cs = max(0, int(round(sec * 100)))
    return f"{cs // 360000}:{(cs // 6000) % 60:02d}:{(cs // 100) % 60:02d}.{cs % 100:02d}"


def wrap_hindi(text: str, max_chars: int) -> str:
    """Wrap text cleanly with balanced line lengths (no lonely 1-word orphan lines)."""
    clean = " ".join(text.split())
    if len(clean) <= max_chars:
        return clean
    words = clean.split()
    # Try balanced 2-line split first when total fits inside two lines
    if len(clean) <= max_chars * 2 and len(words) >= 2:
        best_i = 1
        best_diff = 10**9
        for i in range(1, len(words)):
            l1 = " ".join(words[:i])
            l2 = " ".join(words[i:])
            if len(l1) <= max_chars + 4 and len(l2) <= max_chars + 4:
                diff = abs(len(l1) - len(l2))
                if diff < best_diff:
                    best_diff = diff
                    best_i = i
        if best_diff < 10**9:
            return " ".join(words[:best_i]) + r"\N" + " ".join(words[best_i:])
    lines: List[str] = []
    cur = ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > max_chars:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return r"\N".join(lines[:3])


def escape_filter_path(path: Path) -> str:
    return path.resolve().as_posix().replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def prepare_styled_frame(
    src_path: Path,
    tw: int,
    th: int,
    crop_variant: int,
    mood: str,
    out_png: Path,
    focus_crop: str = "",
) -> Path:
    """Fit image cleanly with subtle anime color grading & intentional cinematic camera framing."""
    im = Image.open(src_path).convert("RGB")
    w, h = im.size
    fc = (focus_crop or "").strip().lower()
    if fc == "tight_center":
        im = im.crop((int(w * 0.22), int(h * 0.14), int(w * 0.78), int(h * 0.78)))
    elif fc == "upper_center":
        im = im.crop((int(w * 0.18), int(h * 0.04), int(w * 0.82), int(h * 0.66)))
    elif fc == "lower_left":
        im = im.crop((int(w * 0.02), int(h * 0.28), int(w * 0.64), int(h * 0.96)))
    elif fc == "right_third":
        im = im.crop((int(w * 0.28), int(h * 0.06), w, int(h * 0.92)))
    elif fc == "left_third":
        im = im.crop((0, int(h * 0.06), int(w * 0.72), int(h * 0.92)))
    elif fc == "flip":
        im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    elif fc == "full":
        pass
    elif crop_variant == 1:
        im = im.crop((int(w * 0.08), int(h * 0.05), int(w * 0.90), int(h * 0.92)))
    elif crop_variant == 2:
        im = im.crop((int(w * 0.14), int(h * 0.06), w, int(h * 0.94)))
    elif crop_variant == 3:
        im = im.crop((0, int(h * 0.06), int(w * 0.86), int(h * 0.94)))
    elif crop_variant == 4:
        im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)

    cw, ch = im.size
    if cw / ch > tw / th:
        nw = int(ch * tw / th)
        left = (cw - nw) // 2
        im = im.crop((left, 0, left + nw, ch))
    else:
        nh = int(cw * th / tw)
        top = (ch - nh) // 2
        im = im.crop((0, top, cw, top + nh))
    im = im.resize((tw, th), Image.Resampling.LANCZOS)
    im = ImageEnhance.Contrast(im).enhance(1.13)
    im = ImageEnhance.Color(im).enhance(1.15)
    im = ImageEnhance.Sharpness(im).enhance(1.08)

    tint = MOOD_TINT.get(mood)
    if tint:
        ov = Image.new("RGBA", im.size, tint)
        im = Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB")
    im.save(out_png, quality=92)
    return out_png


def make_rain_overlay(width: int, height: int, seed: int, out_png: Path) -> Path:
    """Crisp diagonal anime rain streaks overlay (oversized for smooth continuous fall)."""
    rng = np.random.default_rng(seed)
    pad_w, pad_h = 220, 220
    cw, ch = width + pad_w * 2, height + pad_h * 2
    ov = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)
    for _ in range(180):
        x = int(rng.uniform(0, cw))
        y = int(rng.uniform(0, ch))
        ln = int(rng.integers(45, 115))
        dr.line(
            [(x, y), (x - int(ln * 0.28), y + ln)],
            fill=(195, 225, 255, int(rng.integers(55, 130))),
            width=int(rng.integers(1, 3)),
        )
    ov.save(out_png)
    return out_png


def make_lightning_overlay(width: int, height: int, seed: int, out_png: Path) -> Path:
    """High-contrast glowing white-emerald forked anime lightning bolt layer."""
    rng = np.random.default_rng(seed)
    ov = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)
    for b_idx in range(2):
        x = int(width * (0.28 if b_idx == 0 else 0.72) + rng.uniform(-90, 90))
        y = 0
        pts = [(x, y)]
        while y < height * 0.78:
            x += int(rng.uniform(-55, 55))
            y += int(rng.uniform(45, 95))
            pts.append((x, y))
        glow_col = (110, 250, 210, 145) if b_idx == 0 else (160, 220, 255, 145)
        dr.line(pts, fill=glow_col, width=10)
        dr.line(pts, fill=(245, 255, 255, 235), width=3)
    ov = ov.filter(ImageFilter.GaussianBlur(radius=1.1))
    ov.save(out_png)
    return out_png


def generate_procedural_anime_bg(width: int, height: int, seed_key: str, mood: str, out_png: Path) -> Path:
    seed = int(hashlib.md5(seed_key.encode("utf-8")).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    c_dark, c_mid, c_accent = MOOD_PALETTES.get(mood, MOOD_PALETTES["dramatic"])

    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    nx, ny = xx / max(1, width - 1), yy / max(1, height - 1)
    grad = np.clip(0.65 * ny + 0.35 * nx, 0.0, 1.0)[..., None]
    base = np.array(c_dark, np.float32) * (1.0 - grad) + np.array(c_mid, np.float32) * (0.5 * grad)

    cx, cy = float(rng.uniform(0.28, 0.72)), float(rng.uniform(0.24, 0.56))
    dist = np.sqrt(((nx - cx) * 1.15) ** 2 + ((ny - cy) * 0.95) ** 2)
    base += np.array(c_accent, np.float32) * (0.38 * np.exp(-(dist ** 2) / 0.10)[..., None])
    vignette = 1.0 - 0.62 * np.clip(((nx - 0.5) * 1.25) ** 2 + ((ny - 0.48) * 1.25) ** 2, 0.0, 1.0)
    base *= vignette[..., None]
    base += rng.normal(0.0, 2.0, size=(height, width, 3)).astype(np.float32)
    img = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), mode="RGB")

    ov = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)
    ar, ag, ab = c_accent
    ox, oy = int(cx * width), int(cy * height)
    for r_i in range(3):
        rad = int(min(width, height) * (0.14 + r_i * 0.09))
        dr.ellipse([ox - rad, oy - rad, ox + rad, oy + rad], outline=(ar, ag, ab, 48 - r_i * 12), width=3)
    for _ in range(24):
        ang = float(rng.uniform(0, 2 * math.pi))
        r0 = int(min(width, height) * float(rng.uniform(0.10, 0.25)))
        r1 = int(max(width, height) * 0.95)
        dr.line(
            [(ox + int(math.cos(ang) * r0), oy + int(math.sin(ang) * r0)),
             (ox + int(math.cos(ang) * r1), oy + int(math.sin(ang) * r1))],
            fill=(ar, ag, ab, 32), width=2,
        )
    # Floating fortress silhouette ridge
    ridge = [(0, height)]
    for si in range(14):
        ridge.append((int(width * si / 13), int(height * float(rng.uniform(0.66, 0.84)))))
    ridge.append((width, height))
    dr.polygon(ridge, fill=(4, 7, 14, 225))
    ov = ov.filter(ImageFilter.GaussianBlur(radius=0.7))
    combined = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
    combined.save(out_png, quality=92)
    return out_png


def make_cinema_scrim(width: int, height: int, bar_h: int, out_png: Path) -> Path:
    """Smooth anamorphic letterbox bars + feathered bottom gradient scrim for crystal-clear captions."""
    arr = np.zeros((height, width, 4), dtype=np.uint8)
    grad_start = int(height * 0.62)
    grad_end = height - bar_h
    if grad_end > grad_start:
        ramp = np.linspace(0.0, 1.0, grad_end - grad_start, dtype=np.float32) ** 1.75
        arr[grad_start:grad_end, :, 3] = np.clip(ramp * 168.0, 0, 255).astype(np.uint8)[:, None]
    if bar_h > 0:
        arr[:bar_h, :, 3] = 252
        arr[height - bar_h:, :, 3] = 252
    Image.fromarray(arr, mode="RGBA").save(out_png)
    return out_png


def make_particle_overlay(width: int, height: int, mode: str, seed: int, out_png: Path) -> Path:
    """Create a transparent glowing embers/ash/speed-lines layer (oversized for snap-free drift)."""
    rng = np.random.default_rng(seed)
    pad = 80 if mode != "speed_lines" else 20
    cw, ch = width + pad * 2, height + pad * 2
    ov = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)
    if mode == "speed_lines":
        cx, cy = cw // 2, ch // 2
        for _ in range(52):
            ang = float(rng.uniform(0, 2 * math.pi))
            r0 = int(min(width, height) * float(rng.uniform(0.34, 0.50)))
            r1 = int(max(cw, ch) * 0.85)
            dr.line(
                [(cx + int(math.cos(ang) * r0), cy + int(math.sin(ang) * r0)),
                 (cx + int(math.cos(ang) * r1), cy + int(math.sin(ang) * r1))],
                fill=(255, 240, 200, int(rng.integers(38, 105))), width=int(rng.integers(2, 5)),
            )
    elif mode == "snow":
        for _ in range(110):
            x, y = int(rng.uniform(0, cw)), int(rng.uniform(0, ch))
            r = int(rng.integers(2, 6))
            dr.ellipse([x - r, y - r, x + r, y + r], fill=(225, 240, 255, int(rng.integers(75, 175))))
    else:  # embers / ash
        for _ in range(100):
            x, y = int(rng.uniform(0, cw)), int(rng.uniform(0, ch))
            r = int(rng.integers(2, 6))
            col = (255, 195, 72) if rng.random() > 0.35 else (95, 240, 185)
            dr.ellipse([x - r, y - r, x + r, y + r], fill=(*col, int(rng.integers(85, 210))))
    ov = ov.filter(ImageFilter.GaussianBlur(radius=0.8))
    ov.save(out_png)
    return out_png


def build_director_ass(
    episode: Dict[str, Any],
    scenes: List[Dict[str, Any]],
    total_dur: float,
    width: int,
    height: int,
    out_ass: Path,
) -> Path:
    font = detect_subtitle_font()
    is_wide = width >= height
    cap_size = 48 if is_wide else 42
    cap_mv = 92 if is_wide else 240
    max_chars = 56 if is_wide else 30
    ch_tag_y = 94 if is_wide else 130
    ch_title_y = 142 if is_wide else 185
    spk_y = cap_mv + 92

    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Caption,{font},{cap_size},&H00FFFFFF,&H0000FFFF,&H0005070C,&HA0000000,-1,0,0,0,100,100,0,0,1,3.8,2.2,2,90,90,{cap_mv},1",
        f"Style: Speaker,{font},24,&H0022E5FF,&H0000FFFF,&H00050A14,&HC8050A14,-1,0,0,0,100,100,3,0,3,8,0,2,90,90,{spk_y},1",
        f"Style: ChapterTag,{font},26,&H0055E8B8,&H0000FFFF,&H00050A14,&HC0050A14,-1,0,0,0,100,100,0,0,3,9,0,7,84,84,{ch_tag_y},1",
        f"Style: ChapterTitle,{font},52,&H00FFFFFF,&H0000FFFF,&H00050A14,&HC0050A14,-1,0,0,0,100,100,0,0,3,12,0,7,84,84,{ch_title_y},1",
        f"Style: Brand,{font},21,&H55E2E8F0,&H0000FFFF,&H00000000,&H00000000,-1,0,0,0,100,100,2,0,1,1.5,0,9,60,64,{92 if is_wide else 56},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        f"Dialogue: 2,{ass_ts(0)},{ass_ts(total_dur)},Brand,,0,0,0,,DRAMAUNWIND STUDIO  •  {episode.get('series_badge', 'SECRET WARS')}",
    ]

    for sc in scenes:
        st = float(sc["start_sec"])
        dur = float(sc["duration_sec"])
        cues = sc.get("cues", [])
        if cues:
            for c in cues:
                c0, c1 = float(c["start_sec"]), float(c["end_sec"]) + 0.08
                col = c.get("color_ass", "&H00FFFFFF")
                lbl = c.get("speaker_label", "")
                txt = wrap_hindi(str(c["text"]), max_chars=max_chars)
                n_lines = txt.count(r"\N") + 1
                if lbl:
                    pill_y = height - cap_mv - (n_lines * int(cap_size * 1.18)) - 24
                    lines.append(
                        f"Dialogue: 4,{ass_ts(c0)},{ass_ts(c1)},Speaker,,0,0,0,,{{\\an2\\pos({width // 2},{pill_y})\\c{col}\\fad(120,120)}}{lbl}"
                    )
                lines.append(
                    f"Dialogue: 3,{ass_ts(c0)},{ass_ts(c1)},Caption,,0,0,0,,{{\\c{col}\\fad(80,80)}}{txt}"
                )
        else:
            fallback_txt = str(sc.get("narration") or "").strip()
            if fallback_txt:
                c0 = float(sc.get("speech_start_sec", st))
                c1 = float(sc.get("speech_end_sec", st + dur))
                lines.append(f"Dialogue: 3,{ass_ts(c0)},{ass_ts(c1)},Caption,,0,0,0,,{wrap_hindi(fallback_txt, max_chars)}")

        if sc.get("show_chapter_card") and sc.get("chapter_title"):
            k0 = st + 0.08
            k1 = min(st + dur - 0.1, k0 + 3.4)
            tag = "SECRET WARS" if sc["index"] == 0 else "अध्याय"
            lines.append(f"Dialogue: 5,{ass_ts(k0)},{ass_ts(k1)},ChapterTag,,0,0,0,,{{\\fad(180,320)}}{tag}")
            lines.append(f"Dialogue: 5,{ass_ts(k0)},{ass_ts(k1)},ChapterTitle,,0,0,0,,{{\\fad(200,340)}}{sc['chapter_title']}")

    out_ass.write_text("\n".join(lines), encoding="utf-8")
    return out_ass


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
    is_wide = width >= height

    mp3_path = OUTPUT_DIR / f"{ep_id}.mp3"
    timings_path = OUTPUT_DIR / f"{ep_id}_timings.json"
    out_mp4 = OUTPUT_DIR / f"{ep_id}.mp4"

    if not mp3_path.exists():
        raise FileNotFoundError(f"Missing audio: {mp3_path}. Run generate_voice.py first.")

    ffmpeg_exe = resolve_ffmpeg()
    audio_dur = probe_duration_sec(mp3_path, ffmpeg_exe)
    t_data = json.loads(timings_path.read_text(encoding="utf-8")) if timings_path.exists() else {}
    scenes: List[Dict[str, Any]] = list(t_data.get("scenes", []))
    if not scenes:
        raw_scenes = episode.get("scenes", [])
        per = audio_dur / max(1, len(raw_scenes))
        cur = 0.0
        for i, s in enumerate(raw_scenes):
            scenes.append({**s, "index": i, "start_sec": cur, "duration_sec": per})
            cur += per

    zp_w = int(round(width * 1.12 / 2) * 2)
    zp_h = int(round(height * 1.12 / 2) * 2)

    # Track how many times each artwork file is used so consecutive repeats get distinct crop variants
    bg_use_count: Dict[str, int] = {}

    with tempfile.TemporaryDirectory(prefix=f"sw_dir_{ep_id}_") as tmp:
        tmp_dir = Path(tmp)
        part_cache: Dict[str, Path] = {}
        for p_mode in ("embers", "snow", "speed_lines"):
            part_cache[p_mode] = make_particle_overlay(width, height, p_mode, seed=hash(p_mode) & 0xFFFF, out_png=tmp_dir / f"p_{p_mode}.png")
        rain_png = make_rain_overlay(width, height, seed=404, out_png=tmp_dir / "vfx_rain.png")
        bolt_png = make_lightning_overlay(width, height, seed=909, out_png=tmp_dir / "vfx_lightning.png")

        seg_files: List[Path] = []
        for i, sc in enumerate(scenes):
            dur = max(0.8, float(sc.get("duration_sec", 4.0)))
            frames = max(1, int(round(dur * fps)))
            mood = str(sc.get("mood", "dramatic"))
            focus_crop = str(sc.get("focus_crop") or "")
            vfx_mode = str(sc.get("vfx") or "none").strip().lower()
            bg_name = str(sc.get("background_file") or "").strip()
            bg_path = (BG_DIR / bg_name) if bg_name else None
            # Auto-upgrade any image keyframe to its companion animated .mp4 hero clip when present!
            if bg_path and bg_path.suffix.lower() not in (".mp4", ".mov", ".webm", ".mkv"):
                hero_mp4 = bg_path.with_suffix(".mp4")
                if hero_mp4.exists():
                    bg_path = hero_mp4
            seg_mp4 = tmp_dir / f"seg_{i:03d}.mp4"

            is_video_loop = bool(bg_path and bg_path.exists() and bg_path.suffix.lower() in (".mp4", ".mov", ".webm", ".mkv"))
            if is_video_loop and bg_path is not None:
                # Smooth ping-pong boomerang loop + lanczos 1080p upscale & subtle crispness sharpen
                fade_out = max(0.2, dur - 0.24)
                clip_dur = max(0.5, probe_duration_sec(bg_path, ffmpeg_exe))
                slow_factor = 1.35 if clip_dur < dur * 0.6 else 1.0
                boomerang = (
                    f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
                    f"crop={width}:{height},unsharp=5:5:0.45:5:5:0.0,setpts={slow_factor}*PTS,"
                    f"fps={fps},split[fwd][rev];"
                    f"[rev]reverse[rev_out];"
                    f"[fwd][rev_out]concat=n=2:v=1:a=0,vignette=PI/6.5,loop=loop=-1:size=600:start=0,"
                    f"fade=t=in:st=0:d=0.20,fade=t=out:st={fade_out:.3f}:d=0.22,format=yuv420p"
                )
                cmd = [
                    ffmpeg_exe, "-y", "-i", str(bg_path), "-t", f"{dur:.3f}",
                    "-filter_complex", boomerang, "-an",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(seg_mp4),
                ]
            else:
                if bg_path and bg_path.exists():
                    seen = bg_use_count.get(bg_name, 0)
                    bg_use_count[bg_name] = seen + 1
                    img_src = prepare_styled_frame(
                        bg_path, zp_w, zp_h, seen % 5, mood, tmp_dir / f"bg_{i:03d}.png", focus_crop=focus_crop
                    )
                else:
                    img_src = generate_procedural_anime_bg(
                        zp_w, zp_h, seed_key=f"{ep_id}_{i}_{sc.get('visual_prompt','')}",
                        mood=mood, out_png=tmp_dir / f"bg_{i:03d}.png",
                    )

                cam = str(sc.get("camera") or ["zoom_in", "zoom_out", "pan_left", "pan_right"][i % 4])
                if cam == "zoom_out":
                    zp = f"zoompan=z='if(eq(on,1),1.12,max(1.0,zoom-0.00075))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps}"
                elif cam == "pan_left":
                    zp = f"zoompan=z='1.10':x='(iw-iw/zoom)*(1-on/{frames})':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps}"
                elif cam == "pan_right":
                    zp = f"zoompan=z='1.10':x='(iw-iw/zoom)*on/{frames}':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps}"
                elif cam == "punch_shake":
                    zp = (
                        f"zoompan=z='if(lt(on,10),1.15-0.005*on,min(zoom+0.0006,1.13))':"
                        f"x='iw/2-(iw/zoom/2)+if(lt(on,14),sin(on*2.9)*18*(1-on/14),0)':"
                        f"y='ih/2-(ih/zoom/2)+if(lt(on,14),cos(on*3.5)*12*(1-on/14),0)':"
                        f"d={frames}:s={width}x{height}:fps={fps}"
                    )
                else:  # zoom_in
                    zp = f"zoompan=z='min(zoom+0.00075,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps}"

                p_mode = str(sc.get("particles", "embers"))
                if p_mode not in part_cache:
                    p_mode = "embers"
                p_png = part_cache[p_mode]
                fade_out = max(0.2, dur - 0.24)
                fx_filters: List[str] = []
                if sc.get("impact_flash"):
                    fx_filters.append("eq=brightness='if(lt(t,0.14),0.26*(1-t/0.14),0)':eval=frame")
                if vfx_mode == "flicker":
                    fx_filters.append("eq=brightness='0.03*sin(t*10.5)+0.02*cos(t*17.2)':eval=frame")
                elif vfx_mode == "glitch":
                    fx_filters.append(
                        "format=gbrp,rgbashift=rh=14:bv=-10:edge=smear:enable='lt(t,0.42)',format=yuv420p"
                    )
                fx_chain = ("," + ",".join(fx_filters)) if fx_filters else ""

                if p_mode == "speed_lines":
                    ov_expr = "x='-20+sin(t*42)*8':y='-20+cos(t*36)*6':format=auto"
                elif p_mode == "snow":
                    ov_expr = "x='-80+sin(t*0.85)*26':y='-80+cos(t*0.65)*32':format=auto"
                else:
                    ov_expr = "x='-80+sin(t*1.1)*24':y='-80+cos(t*0.8)*36':format=auto"

                inputs = ["-i", str(img_src), "-loop", "1", "-i", str(p_png)]
                p_drift = (
                    f"[1:v]format=rgba,colorchannelmixer=aa=0.58[p];"
                    f"[0:v]{zp}{fx_chain},vignette=PI/4.8[base];"
                    f"[base][p]overlay={ov_expr}[comp1];"
                )
                last_pad = "[comp1]"
                if vfx_mode == "rain":
                    inputs.extend(["-loop", "1", "-i", str(rain_png)])
                    p_drift += (
                        f"[2:v]format=rgba,colorchannelmixer=aa=0.68[rn];"
                        f"{last_pad}[rn]overlay=x='-mod(t*190\\,220)':y='mod(t*680\\,220)-220':format=auto[comp2];"
                    )
                    last_pad = "[comp2]"
                elif vfx_mode == "lightning":
                    inputs.extend(["-loop", "1", "-i", str(bolt_png)])
                    p_drift += (
                        f"[2:v]format=rgba[lt];"
                        f"{last_pad}[lt]overlay=0:0:format=auto:enable='between(t,0.06,0.22)+between(t,0.34,0.42)'[comp2];"
                    )
                    last_pad = "[comp2]"
                p_drift += f"{last_pad}fade=t=in:st=0:d=0.20,fade=t=out:st={fade_out:.3f}:d=0.22,format=yuv420p"

                cmd = [
                    ffmpeg_exe, "-y",
                    *inputs,
                    "-t", f"{dur:.3f}",
                    "-filter_complex", p_drift,
                    "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", str(seg_mp4),
                ]

            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            seg_files.append(seg_mp4)
            if (i + 1) % 8 == 0 or i + 1 == len(scenes):
                print(f"Rendered anime cut {i + 1}/{len(scenes)}")

        concat_txt = tmp_dir / "concat.txt"
        concat_txt.write_text("\n".join(f"file '{s.as_posix()}'" for s in seg_files), encoding="utf-8")
        vis_mp4 = tmp_dir / "visual.mp4"
        subprocess.run(
            [ffmpeg_exe, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(vis_mp4)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

        # Build styled ASS subtitles + slam-in chapter cards + smooth cinema scrim/letterbox
        ass_path = build_director_ass(episode, scenes, audio_dur, width, height, tmp_dir / "director.ass")
        ass_esc = escape_filter_path(ass_path)
        bar_h = 74 if is_wide else 0
        scrim_png = make_cinema_scrim(width, height, bar_h, tmp_dir / "cinema_scrim.png")
        vf_final = f"[0:v][2:v]overlay=0:0:format=auto,ass='{ass_esc}',format=yuv420p[vout]"

        subprocess.run(
            [
                ffmpeg_exe, "-y",
                "-i", str(vis_mp4),
                "-i", str(mp3_path),
                "-i", str(scrim_png),
                "-filter_complex", vf_final,
                "-map", "[vout]", "-map", "1:a",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k",
                "-preset", "fast", "-crf", "21",
                "-movflags", "+faststart", "-shortest",
                str(out_mp4),
            ],
            check=True,
        )

    size_mb = out_mp4.stat().st_size / (1024 * 1024)
    print(f"ANIME EPISODE READY: {out_mp4} ({size_mb:.2f} MB)")
    return out_mp4


def main() -> int:
    parser = argparse.ArgumentParser(description="Render 2.5D anime episode MP4.")
    parser.add_argument("--episode", required=True)
    parser.add_argument("--aspect-ratio", choices=["9:16", "16:9"], default=None)
    parser.add_argument("--fps", type=int, default=30)
    args = parser.parse_args()
    render_episode_video(args.episode, aspect_ratio_override=args.aspect_ratio, fps=args.fps)
    return 0


if __name__ == "__main__":
    sys.exit(main())
