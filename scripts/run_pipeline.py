"""End-to-end Secret Wars video pipeline runner: voice -> render -> optional YouTube upload."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent


def run_step(cmd: list[str]) -> None:
    print(f"\n>>> Running: {' '.join(cmd)}")
    res = subprocess.run(cmd)
    if res.returncode != 0:
        raise SystemExit(res.returncode)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run full Secret Wars video generation + upload pipeline.")
    parser.add_argument("--episode", default="ep01", help="Episode ID under episodes/ (default: ep01).")
    parser.add_argument("--skip-upload", action="store_true", help="Skip YouTube upload (render & save artifacts only).")
    parser.add_argument("--tts", choices=["edge", "kokoro"], default="edge", help="Primary TTS engine (default: edge).")
    parser.add_argument("--aspect-ratio", choices=["9:16", "16:9"], default=None, help="Optional aspect ratio override.")
    args = parser.parse_args()

    py = sys.executable
    run_step([py, str(SCRIPTS_DIR / "generate_voice.py"), "--episode", args.episode, "--tts", args.tts])
    run_step([py, str(SCRIPTS_DIR / "generate_thumbnail.py"), "--episode", args.episode])

    render_cmd = [py, str(SCRIPTS_DIR / "render_video.py"), "--episode", args.episode]
    if args.aspect_ratio:
        render_cmd.extend(["--aspect-ratio", args.aspect_ratio])
    run_step(render_cmd)

    if args.skip_upload:
        print("\nSkipping YouTube upload (--skip-upload enabled).")
    else:
        run_step([py, str(SCRIPTS_DIR / "upload_youtube.py"), "--episode", args.episode])

    print("\nPipeline finished successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
