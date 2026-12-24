"""Export hero_animate scenes into a clean manifest for the zero-Wan Colab T4 I2V notebook."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EPISODES_DIR = ROOT / "episodes"
RAW_BASE = "https://raw.githubusercontent.com/Sooraj0845/dramaunwind-studio/main/assets/backgrounds"


def export_manifest(episode_id: str) -> Path:
    ep_path = EPISODES_DIR / f"{episode_id}.json"
    if not ep_path.exists():
        ep_path = Path(episode_id)
    episode = json.loads(ep_path.read_text(encoding="utf-8"))
    ep_id = str(episode["id"])

    seen_files = set()
    shots = []
    for idx, sc in enumerate(episode.get("scenes", [])):
        if not sc.get("hero_animate"):
            continue
        bg_file = str(sc.get("background_file", "")).strip()
        if not bg_file or bg_file in seen_files:
            continue
        seen_files.add(bg_file)
        target_mp4 = Path(bg_file).with_suffix(".mp4").name
        shots.append(
            {
                "scene_index": idx + 1,
                "source_image": bg_file,
                "source_url": f"{RAW_BASE}/{bg_file}",
                "target_mp4": target_mp4,
                "motion_prompt": str(
                    sc.get("motion_prompt")
                    or "Smooth cinematic dark anime motion, subtle atmospheric particles, billowing cloak, consistent cel-shaded linework, dramatic lighting"
                ),
                "speaker": sc.get("speaker", "NARRATOR"),
                "vfx": sc.get("vfx", "none"),
            }
        )

    out_path = EPISODES_DIR / f"{ep_id}_hero_shots.json"
    out_path.write_text(
        json.dumps(
            {
                "episode": ep_id,
                "engine_policy": "NO_WAN — LTX-Video 2B primary, SVD 1.0 14-frame FP16 fallback",
                "count": len(shots),
                "shots": shots,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Exported {len(shots)} hero shots -> {out_path}")
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Export hero_animate shots JSON for Colab T4 animator.")
    parser.add_argument("--episode", required=True)
    args = parser.parse_args()
    export_manifest(args.episode)
    return 0


if __name__ == "__main__":
    sys.exit(main())
