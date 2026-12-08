"""Exports copy-pasteable Google Flow AI (2D Anime IDCU style) vertical 9:16 prompts for Sharma Niwas episodes."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import List

from app.data import get_episode
from app.providers.sharma_niwas_renderer import build_anime_flow_prompts


def export_prompts_markdown(ep_start: int = 1, ep_end: int = 12, out_file: Path | None = None) -> str:
    lines: List[str] = [
        "# Sharma Niwas — Google Flow AI 2D Anime Prompts (Nano Banana 2.1 + Video -> Ingredients)",
        "",
        "Generate each scene in **Google Flow** (`https://labs.google/fx/tools/flow`, `9:16`, **Return silent videos OFF**):",
        "1. **Nano Banana 2.1 (0-credit `9:16` Keyframe):** Generate the crisp hand-drawn 2D anime comedy keyframe image.",
        "2. **Video -> Ingredients (`9:16` with native Hindi audio + SFX):** Pass the keyframe as ingredient + the video prompt for synchronized Hindi lip-sync speech, exaggerated 2D anime reactions, and meme sound effects.",
        "3. Upload clips into `assets/flow_clips/epXXX/scene_YY.mp4` — the pipeline automatically applies the configured `1.10x` speed sync, trims silence cleanly, adds Hindi captions, and publishes!",
        "",
    ]
    for ep_num in range(ep_start, ep_end + 1):
        ep = get_episode(ep_num)
        prompts = build_anime_flow_prompts(ep)
        lines.append(f"## {ep['title']} (`assets/flow_clips/ep{ep_num:03d}/`)")
        for idx, beat in enumerate(ep["beats"], start=1):
            pair = prompts[idx]
            lines.append(f"- **`scene_{idx:02d}.mp4`** ({beat['speaker']} — *{beat['hindi']}*):")
            lines.append(f"  - **Nano Banana 2.1 (0-credit `9:16` Keyframe):** `{pair['keyframe_prompt']}`")
            lines.append(f"  - **Video -> Ingredients (`9:16` Native Hindi + SFX):** `{pair['video_prompt']}`")
        lines.append("")
    content = "\n".join(lines)
    if out_file is not None:
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(content, encoding="utf-8")
    return content


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Export Flow AI prompts for Sharma Niwas episodes.")
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--end", type=int, default=12)
    parser.add_argument("--out", default="docs/flow_prompts.md")
    args = parser.parse_args()
    export_prompts_markdown(args.start, args.end, Path(args.out))
    print(f"Exported Flow AI prompts Ep {args.start}-{args.end} to {args.out}")
