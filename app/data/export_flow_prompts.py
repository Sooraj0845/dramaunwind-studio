"""Exports copy-pasteable Google Flow AI (Veo 3) vertical 9:16 prompts for Sharma Niwas episodes."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import List

from app.data import get_episode
from app.providers.sharma_niwas_renderer import build_3d_pixar_prompts


def export_prompts_markdown(ep_start: int = 3, ep_end: int = 12, out_file: Path | None = None) -> str:
    lines: List[str] = [
        "# Sharma Niwas — Google Flow AI (Veo 3) Video Clip Prompts",
        "",
        "Generate clips in **Google Flow** (`https://labs.google/fx/tools/flow`, 9:16 vertical) using your Google AI Pro credits,",
        "then upload each `.mp4` into `assets/flow_clips/epXXX/scene_YY.mp4` in your GitHub repository.",
        "The automation pipeline automatically stitches them with **Gemini Expressive Multi-Voice Hindi TTS**, meme SFX, and Hindi captions!",
        "",
    ]
    for ep_num in range(ep_start, ep_end + 1):
        ep = get_episode(ep_num)
        prompts = build_3d_pixar_prompts(ep)
        lines.append(f"## {ep['title']} (`assets/flow_clips/ep{ep_num:03d}/`)")
        for idx, beat in enumerate(ep["beats"], start=1):
            lines.append(f"- **`scene_{idx:02d}.mp4`** ({beat['speaker']} — *{beat['hindi']}*):")
            lines.append(f"  `{prompts[idx]}`")
        lines.append("")
    content = "\n".join(lines)
    if out_file is not None:
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(content, encoding="utf-8")
    return content


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Export Flow AI prompts for Sharma Niwas episodes.")
    parser.add_argument("--start", type=int, default=3)
    parser.add_argument("--end", type=int, default=12)
    parser.add_argument("--out", default="docs/flow_prompts.md")
    args = parser.parse_args()
    export_prompts_markdown(args.start, args.end, Path(args.out))
    print(f"Exported Flow AI prompts Ep {args.start}-{args.end} to {args.out}")
