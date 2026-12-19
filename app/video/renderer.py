"""FFmpeg video assembler & renderer with 4 distinct genre editing styles."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

from app.audio.sfx_and_music import synthesize_music_bed, synthesize_sfx
from app.data import EpisodeSpec
from app.providers.script_providers import GeneratedScript
from app.providers.sharma_niwas_renderer import BeatTiming
from app.providers.visual_providers import SceneVisualAsset


def resolve_ffmpeg_exe() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    if importlib.util.find_spec("imageio_ffmpeg") is not None:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    raise FileNotFoundError("FFmpeg not found on PATH and imageio-ffmpeg is not installed.")


def resolve_ffprobe_exe() -> str | None:
    return shutil.which("ffprobe")


@dataclass
class EditStyleProfile:
    transition: str
    transition_duration: float
    color_filter: str
    music_volume: float


STYLE_PROFILES: Dict[str, EditStyleProfile] = {
    "mythology": EditStyleProfile(
        transition="dissolve",
        transition_duration=0.45,
        color_filter="eq=contrast=1.06:saturation=1.15:brightness=0.02",
        music_volume=0.08,
    ),
    "mystery": EditStyleProfile(
        transition="fadeblack",
        transition_duration=0.40,
        color_filter="eq=contrast=1.14:saturation=0.82:brightness=-0.02",
        music_volume=0.09,
    ),
    "comedy": EditStyleProfile(
        transition="wipeleft",
        transition_duration=0.25,
        color_filter="eq=contrast=1.08:saturation=1.22:brightness=0.04",
        music_volume=0.08,
    ),
    "science": EditStyleProfile(
        transition="hlslice",
        transition_duration=0.30,
        color_filter="eq=contrast=1.10:saturation=1.12:brightness=0.02",
        music_volume=0.08,
    ),
}


def _escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape Windows colons and backslashes for FFmpeg filter_complex/subtitles."""
    raw = str(path.resolve()).replace("\\", "/")
    return raw.replace(":", "\\:")


def probe_media_info(video_path: Path, ffmpeg_exe: str) -> Dict[str, object]:
    """Inspect duration, width, height, fps, video codec, and audio stream."""
    ffprobe_exe = resolve_ffprobe_exe()
    if ffprobe_exe:
        cmd = [
            ffprobe_exe,
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(video_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if proc.returncode == 0:
            data = json.loads(proc.stdout)
            v_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
            a_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
            return {
                "duration_sec": float(data.get("format", {}).get("duration", 0.0)),
                "width": int(v_stream.get("width", 0)) if v_stream else 0,
                "height": int(v_stream.get("height", 0)) if v_stream else 0,
                "has_video": v_stream is not None,
                "has_audio": a_stream is not None,
                "video_codec": v_stream.get("codec_name") if v_stream else "",
                "audio_codec": a_stream.get("codec_name") if a_stream else "",
            }

    # Fallback when only ffmpeg is installed (parse `ffmpeg -i` stderr)
    proc = subprocess.run([ffmpeg_exe, "-i", str(video_path)], capture_output=True, text=True, timeout=30)
    stderr = proc.stderr
    dur_m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", stderr)
    duration_sec = 0.0
    if dur_m:
        duration_sec = int(dur_m.group(1)) * 3600 + int(dur_m.group(2)) * 60 + float(dur_m.group(3))
    res_m = re.search(r"Video:\s*([a-zA-Z0-9_]+).*?,\s*(\d{3,4})x(\d{3,4})", stderr)
    aud_m = re.search(r"Audio:\s*([a-zA-Z0-9_]+)", stderr)
    return {
        "duration_sec": round(duration_sec, 2),
        "width": int(res_m.group(2)) if res_m else 0,
        "height": int(res_m.group(3)) if res_m else 0,
        "has_video": res_m is not None,
        "has_audio": aud_m is not None,
        "video_codec": res_m.group(1) if res_m else "",
        "audio_codec": aud_m.group(1) if aud_m else "",
    }


def render_short_video(
    script: GeneratedScript,
    scene_clips: List[SceneVisualAsset],
    voiceover_wav: Path,
    subtitle_ass: Path,
    out_mp4: Path,
    work_dir: Path,
) -> Dict[str, object]:
    """Assemble scenes with genre transitions, audio ducking, SFX, and subtitles into 1080x1920 MP4."""
    ffmpeg_exe = resolve_ffmpeg_exe()
    profile = STYLE_PROFILES.get(script.category, STYLE_PROFILES["mythology"])
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    if not scene_clips:
        raise ValueError("No scene clips provided to renderer.")

    # Calculate true voice duration
    voice_info = probe_media_info(voiceover_wav, ffmpeg_exe)
    voice_dur = max(float(voice_info["duration_sec"]), 35.0)
    raw_scene_total = sum(c.duration_sec for c in scene_clips)
    scale = voice_dur / max(raw_scene_total, 1.0)

    # Synthesize category-specific original music bed
    music_wav = work_dir / "music_bed.wav"
    music_meta = synthesize_music_bed(script.category, voice_dur + 2.0, music_wav)

    # Build FFmpeg inputs: [0..N-1] = scene mp4s, [N] = voice, [N+1] = music, [N+2..] = sfx
    cmd: List[str] = [ffmpeg_exe, "-y"]
    scaled_durs: List[float] = []
    for clip in scene_clips:
        cmd.extend(["-i", str(clip.clip_path)])
        scaled_durs.append(max(2.5, round(clip.duration_sec * scale, 2)))

    voice_idx = len(scene_clips)
    music_idx = voice_idx + 1
    cmd.extend(["-i", str(voiceover_wav), "-i", str(music_wav)])

    sfx_inputs: List[tuple[int, float]] = []
    t_cursor = 0.0
    for i, scene in enumerate(script.scenes):
        if scene.sfx_cue and scene.sfx_cue != "none":
            sfx_path = work_dir / f"sfx_{scene.index}_{scene.sfx_cue}.wav"
            synthesize_sfx(scene.sfx_cue, sfx_path)
            sfx_idx = len(scene_clips) + 2 + len(sfx_inputs)
            cmd.extend(["-i", str(sfx_path)])
            sfx_inputs.append((sfx_idx, t_cursor))
        t_cursor += scaled_durs[i]

    # Build video filter chain with time-scaled clips + xfade transitions + color grade + ASS subtitles
    filter_parts: List[str] = []
    for i, clip in enumerate(scene_clips):
        pts_factor = scaled_durs[i] / max(clip.duration_sec, 0.1)
        filter_parts.append(
            f"[{i}:v]setpts={pts_factor:.4f}*PTS,scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,fps=30,format=yuv420p[v{i}]"
        )

    if len(scene_clips) == 1:
        v_chain = "[v0]"
    else:
        prev_label = "v0"
        offset = max(0.5, scaled_durs[0] - profile.transition_duration)
        for i in range(1, len(scene_clips)):
            out_label = f"vx{i}"
            td = min(profile.transition_duration, scaled_durs[i] * 0.35)
            filter_parts.append(
                f"[{prev_label}][v{i}]xfade=transition={profile.transition}:duration={td:.2f}:offset={offset:.2f}[{out_label}]"
            )
            prev_label = out_label
            offset += max(0.5, scaled_durs[i] - td)
        v_chain = f"[{prev_label}]"

    escaped_ass = _escape_ffmpeg_filter_path(subtitle_ass)
    filter_parts.append(f"{v_chain}{profile.color_filter},ass='{escaped_ass}'[vout]")

    # Audio chain: crisp vocal clarity + subtle ducked music bed (normalize=0 keeps voice unattenuated)
    filter_parts.append(
        f"[{voice_idx}:a]aresample=44100,highpass=f=85,acompressor=threshold=-18dB:ratio=3:attack=5:release=60,volume=1.35[voice]"
    )
    filter_parts.append(f"[{music_idx}:a]aresample=44100,volume={profile.music_volume}[music]")
    mix_inputs = "[voice][music]"
    mix_count = 2
    for idx, (sfx_idx, start_sec) in enumerate(sfx_inputs):
        delay_ms = max(0, int(round(start_sec * 1000)))
        filter_parts.append(f"[{sfx_idx}:a]aresample=44100,adelay={delay_ms}|{delay_ms},volume=0.25[sfx{idx}]")
        mix_inputs += f"[sfx{idx}]"
        mix_count += 1

    filter_parts.append(
        f"{mix_inputs}amix=inputs={mix_count}:duration=first:dropout_transition=2:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
    )

    cmd.extend(
        [
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "21",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "30",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            "-shortest",
            str(out_mp4),
        ]
    )

    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if proc.returncode != 0 or not out_mp4.exists():
        raise RuntimeError(f"FFmpeg render failed: {proc.stderr[-600:]}")

    final_info = probe_media_info(out_mp4, ffmpeg_exe)
    return {
        "video_path": str(out_mp4),
        "media_info": final_info,
        "music_license": music_meta,
        "style_profile": script.category,
    }


def render_sharma_niwas_episode(
    episode: EpisodeSpec,
    timings: List[BeatTiming],
    total_duration_sec: float,
    visual_mp4: Path,
    voiceover_wav: Path,
    subtitle_ass: Path,
    out_mp4: Path,
    work_dir: Path,
    native_flow_audio: bool = False,
) -> Dict[str, object]:
    """Assemble Sharma Niwas episode (preserves Flow native dialogue+SFX audio when active)."""
    ffmpeg_exe = resolve_ffmpeg_exe()
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    music_wav = work_dir / "music_bed.wav"
    music_style = str(episode.get("style_profile", "sitcom")) if isinstance(episode, dict) else "sitcom"
    music_meta = synthesize_music_bed(music_style, total_duration_sec + 1.0, music_wav)

    escaped_ass = _escape_ffmpeg_filter_path(subtitle_ass)
    if native_flow_audio:
        cmd: List[str] = [ffmpeg_exe, "-y", "-i", str(visual_mp4), "-i", str(voiceover_wav)]
        filter_parts: List[str] = [
            f"[0:v]scale=1080:1920,fps=30,ass='{escaped_ass}'[vout]",
            "[1:a]aresample=44100,highpass=f=70,loudnorm=I=-14:TP=-1.5:LRA=11[aout]",
        ]
    else:
        cmd = [ffmpeg_exe, "-y", "-i", str(visual_mp4), "-i", str(voiceover_wav), "-i", str(music_wav)]
        sfx_inputs: List[tuple[int, float]] = []
        for bt in timings:
            if bt.sfx and bt.sfx != "none":
                sfx_path = work_dir / f"sfx_{bt.index}_{bt.sfx}.wav"
                synthesize_sfx(bt.sfx, sfx_path)
                sfx_idx = 3 + len(sfx_inputs)
                cmd.extend(["-i", str(sfx_path)])
                # Place impact/punchline SFX right at end of punchline or reaction start
                trigger_sec = bt.start_sec if bt.sfx in ("whoosh", "whistle_blow") else max(0.1, bt.end_sec - 0.15)
                sfx_inputs.append((sfx_idx, trigger_sec))

        filter_parts = [
            f"[0:v]scale=1080:1920,fps=30,eq=contrast=1.06:saturation=1.18:brightness=0.02,ass='{escaped_ass}'[vout]",
            "[1:a]aresample=44100,highpass=f=85,acompressor=threshold=-18dB:ratio=3:attack=5:release=60,volume=1.38[voice]",
            "[2:a]aresample=44100,volume=0.08[music]",
        ]
        mix_inputs = "[voice][music]"
        mix_count = 2
        for idx, (sfx_idx, start_sec) in enumerate(sfx_inputs):
            delay_ms = max(0, int(round(start_sec * 1000)))
            filter_parts.append(f"[{sfx_idx}:a]aresample=44100,adelay={delay_ms}|{delay_ms},volume=0.28[sfx{idx}]")
            mix_inputs += f"[sfx{idx}]"
            mix_count += 1

        filter_parts.append(
            f"{mix_inputs}amix=inputs={mix_count}:duration=first:dropout_transition=2:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
        )

    cmd.extend(
        [
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "30",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            "-shortest",
            str(out_mp4),
        ]
    )

    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if proc.returncode != 0 or not out_mp4.exists():
        raise RuntimeError(f"Sharma Niwas FFmpeg render failed: {proc.stderr[-600:]}")

    final_info = probe_media_info(out_mp4, ffmpeg_exe)
    return {
        "video_path": str(out_mp4),
        "media_info": final_info,
        "music_license": music_meta,
        "style_profile": "sitcom",
    }
