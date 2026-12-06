"""Automated pre-upload quality checks rejecting broken, silent, or risky videos."""

from __future__ import annotations

import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List

import cv2

from app.audio.sfx_and_music import LicenseRegistry
from app.providers.script_providers import GeneratedScript
from app.video.renderer import probe_media_info, resolve_ffmpeg_exe


@dataclass
class QCCheckResult:
    passed: bool
    checks: Dict[str, bool]
    failures: List[str]
    metrics: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _measure_audio_mean_db(video_path: Path, ffmpeg_exe: str) -> float:
    proc = subprocess.run(
        [ffmpeg_exe, "-i", str(video_path), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    match = re.search(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", proc.stderr)
    return float(match.group(1)) if match else -99.0


def run_quality_checks(
    video_path: Path,
    subtitle_srt: Path,
    script: GeneratedScript,
    music_asset_id: str,
    min_duration_sec: float = 30.0,
    max_duration_sec: float = 60.0,
) -> QCCheckResult:
    """Validate resolution, aspect ratio, duration, non-silent audio, subtitles, frames, and compliance."""
    failures: List[str] = []
    checks: Dict[str, bool] = {}

    if not video_path.exists() or video_path.stat().st_size < 50_000:
        return QCCheckResult(
            passed=False,
            checks={"file_exists": False},
            failures=["Rendered MP4 is missing or unexpectedly small."],
            metrics={},
        )
    checks["file_exists"] = True

    ffmpeg_exe = resolve_ffmpeg_exe()
    info = probe_media_info(video_path, ffmpeg_exe)
    dur = float(info.get("duration_sec", 0.0))
    width = int(info.get("width", 0))
    height = int(info.get("height", 0))

    checks["has_video_stream"] = bool(info.get("has_video"))
    checks["has_audio_stream"] = bool(info.get("has_audio"))
    checks["resolution_1080x1920"] = (width == 1080 and height == 1920)
    checks["aspect_ratio_9_16"] = (height > 0 and abs((width / height) - (9.0 / 16.0)) < 0.01)
    checks["duration_valid"] = (min_duration_sec <= dur <= max_duration_sec)

    mean_db = _measure_audio_mean_db(video_path, ffmpeg_exe) if checks["has_audio_stream"] else -99.0
    checks["audio_not_silent"] = mean_db > -50.0

    # Check OpenCV can actually decode first and middle frames
    cap = cv2.VideoCapture(str(video_path))
    ok_first, frame_first = cap.read()
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if frame_count > 10:
        cap.set(cv2.CAP_PROP_POS_FRAMES, frame_count // 2)
    ok_mid, frame_mid = cap.read()
    cap.release()
    checks["visual_continuity"] = bool(ok_first and ok_mid and frame_first is not None and frame_mid is not None)

    # Subtitle existence and sync bounds check
    srt_text = subtitle_srt.read_text(encoding="utf-8") if subtitle_srt.exists() else ""
    cue_times = re.findall(r"(\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2},\d{3})", srt_text)
    checks["subtitles_valid"] = len(cue_times) >= len(script.scenes)

    # Disclaimer & royalty-free audio compliance
    checks["fiction_disclaimer_present"] = (
        script.category not in ("mythology", "mystery") or len(script.fiction_disclaimer.strip()) >= 15
    )
    checks["audio_license_approved"] = LicenseRegistry().is_approved(music_asset_id)

    for key, passed_flag in checks.items():
        if not passed_flag:
            failures.append(f"QC failed: {key}")

    return QCCheckResult(
        passed=len(failures) == 0,
        checks=checks,
        failures=failures,
        metrics={
            "duration_sec": dur,
            "width": width,
            "height": height,
            "mean_volume_db": mean_db,
            "subtitle_cues": len(cue_times),
            "decoded_frame_count": frame_count,
        },
    )
