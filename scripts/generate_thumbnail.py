"""High-CTR 1280x720 movie-poster thumbnail generator for Secret Wars episodes."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
EPISODES_DIR = ROOT / "episodes"
BG_DIR = ROOT / "assets" / "backgrounds"
OUTPUT_DIR = ROOT / "output"

W, H = 1280, 720


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    c = hex_color.strip().lstrip("#")
    if len(c) == 6:
        return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return (52, 211, 153)


def find_bold_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        r"C:\Windows\Fonts\impact.ttf",
        r"C:\Windows\Fonts\NirmalaB.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def build_thumbnail(episode_id: str) -> Path:
    ep_path = EPISODES_DIR / f"{episode_id}.json"
    if not ep_path.exists():
        ep_path = Path(episode_id)
    episode = json.loads(ep_path.read_text(encoding="utf-8"))
    ep_id = str(episode["id"])
    t_cfg = dict(episode.get("thumbnail") or {})

    bg_file = str(t_cfg.get("background_file") or episode["scenes"][0].get("background_file", "")).strip()
    bg_path = BG_DIR / bg_file if bg_file else None
    if bg_path and bg_path.exists():
        im = Image.open(bg_path).convert("RGB")
        # Crop to 16:9 slightly right-shifted so character breathes beside headline
        cw, ch = im.size
        if cw / ch > W / H:
            nw = int(ch * W / H)
            im = im.crop(((cw - nw) // 2, 0, (cw - nw) // 2 + nw, ch))
        else:
            nh = int(cw * H / W)
            im = im.crop((0, (ch - nh) // 2, cw, (ch - nh) // 2 + nh))
        im = im.resize((W, H), Image.Resampling.LANCZOS)
        im = ImageEnhance.Contrast(im).enhance(1.22)
        im = ImageEnhance.Color(im).enhance(1.20)
        im = ImageEnhance.Sharpness(im).enhance(1.15)
    else:
        im = Image.new("RGB", (W, H), (6, 12, 22))

    accent = hex_to_rgb(str(t_cfg.get("accent", "#34D399")))
    gold = (245, 196, 69)

    # Dark cinema left gradient scrim so giant headline pops on mobile feeds
    arr = np.zeros((H, W, 4), dtype=np.uint8)
    xx = np.linspace(0.0, 1.0, W, dtype=np.float32)
    yy = np.linspace(0.0, 1.0, H, dtype=np.float32)
    left_mask = np.clip((0.72 - xx) / 0.72, 0.0, 1.0) ** 1.35
    bottom_mask = np.clip((yy - 0.55) / 0.45, 0.0, 1.0) ** 1.5
    alpha = np.clip(left_mask[None, :] * 218.0 + bottom_mask[:, None] * 125.0, 0, 232)
    arr[:, :, 0] = 4
    arr[:, :, 1] = 8
    arr[:, :, 2] = 16
    arr[:, :, 3] = alpha.astype(np.uint8)
    base = Image.alpha_composite(im.convert("RGBA"), Image.fromarray(arr, mode="RGBA"))

    # Accent corner glow
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gdr = ImageDraw.Draw(glow)
    gdr.ellipse([-120, H - 300, 420, H + 180], fill=(*accent, 88))
    gdr.rectangle([0, 0, W, H], outline=(*accent, 210), width=10)
    glow = glow.filter(ImageFilter.GaussianBlur(radius=38))
    base = Image.alpha_composite(base, glow)

    dr = ImageDraw.Draw(base)
    kicker = str(t_cfg.get("kicker", "SECRET WARS")).upper()
    headline = str(t_cfg.get("headline", "DOOM WINS")).upper()
    subline = str(t_cfg.get("subline", "HINDI ANIME MOVIE")).upper()
    badge = str(t_cfg.get("badge", ep_id.upper())).upper()

    f_badge = find_bold_font(34)
    f_kick = find_bold_font(40)
    f_head = find_bold_font(104)
    f_sub = find_bold_font(40)

    # Top-left episode pill badge
    bx, by = 52, 46
    bb = dr.textbbox((0, 0), badge, font=f_badge)
    bw, bh = bb[2] - bb[0] + 44, bb[3] - bb[1] + 22
    dr.rounded_rectangle([bx, by, bx + bw, by + bh], radius=10, fill=(*accent, 245))
    dr.text((bx + 22, by + 8), badge, font=f_badge, fill=(4, 10, 14, 255))

    # Kicker
    dr.text((54, 152), kicker, font=f_kick, fill=(*gold, 255), stroke_width=4, stroke_fill=(0, 0, 0, 255))

    # Stacked giant headline
    words = headline.split()
    lines = []
    if len(words) >= 2:
        mid = max(1, len(words) // 2)
        lines = [" ".join(words[:mid]), " ".join(words[mid:])]
    else:
        lines = [headline]
    hy = 212
    for li, ln in enumerate(lines[:2]):
        col = (255, 255, 255, 255) if li == 0 else (*accent, 255)
        dr.text((52, hy), ln, font=f_head, fill=col, stroke_width=9, stroke_fill=(0, 0, 0, 255))
        hy += 116

    # Subline ribbon
    sy = hy + 24
    sb = dr.textbbox((0, 0), subline, font=f_sub)
    dr.rounded_rectangle([52, sy, 52 + sb[2] - sb[0] + 38, sy + sb[3] - sb[1] + 24], radius=8, fill=(220, 38, 38, 240))
    dr.text((71, sy + 9), subline, font=f_sub, fill=(255, 255, 255, 255))

    # Crisp thin border frame
    dr.rectangle([4, 4, W - 5, H - 5], outline=(*gold, 195), width=6)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_jpg = OUTPUT_DIR / f"{ep_id}_thumb.jpg"
    base.convert("RGB").save(out_jpg, quality=92, optimize=True)
    print(f"Saved thumbnail: {out_jpg} ({out_jpg.stat().st_size / 1024:.1f} KB)")
    return out_jpg


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate high-CTR 1280x720 movie-poster thumbnail.")
    parser.add_argument("--episode", required=True)
    args = parser.parse_args()
    build_thumbnail(args.episode)
    return 0


if __name__ == "__main__":
    sys.exit(main())
