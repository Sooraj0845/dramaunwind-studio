"""Synchronized SRT and genre-styled ASS subtitle generator."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

from app.providers.script_providers import GeneratedScript


@dataclass
class SubtitleCue:
    index: int
    start_sec: float
    end_sec: float
    text: str


ASS_STYLE_MAP: Dict[str, str] = {
    "mythology": "Style: Default,Arial,62,&H0037AFD4,&H00FFFFFF,&H00080A14,&H80000000,1,0,0,0,100,100,1,0,1,4,2,2,70,70,220,1",
    "mystery": "Style: Default,Arial,58,&H00FFFFFF,&H00FFFFFF,&H002020B0,&H99000000,1,0,0,0,100,100,1,0,3,4,0,2,70,70,220,1",
    "comedy": "Style: Default,Arial,64,&H0000E5FF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,105,105,0,0,1,5,3,2,65,65,240,1",
    "science": "Style: Default,Arial,58,&H00FFF066,&H00FFFFFF,&H00281408,&H80000000,1,0,0,0,100,100,1,0,1,3,2,2,70,70,220,1",
}


def _fmt_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hrs, rem = divmod(ms_total, 3600000)
    mins, rem = divmod(rem, 60000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def _fmt_ass_time(seconds: float) -> str:
    cs_total = max(0, int(round(seconds * 100)))
    hrs, rem = divmod(cs_total, 360000)
    mins, rem = divmod(rem, 6000)
    secs, cs = divmod(rem, 100)
    return f"{hrs:d}:{mins:02d}:{secs:02d}.{cs:02d}"


def build_subtitle_cues(script: GeneratedScript, total_audio_duration: float) -> List[SubtitleCue]:
    """Scale scene durations proportionally to match real voiceover duration."""
    raw_total = sum(max(s.duration_sec, 1.0) for s in script.scenes)
    target_total = max(total_audio_duration, raw_total)
    scale = target_total / max(raw_total, 1.0)

    cues: List[SubtitleCue] = []
    cursor = 0.0
    for idx, scene in enumerate(script.scenes, start=1):
        dur = round(scene.duration_sec * scale, 2)
        start = round(cursor, 2)
        end = round(cursor + dur - 0.08, 2)
        if end <= start:
            end = round(start + 0.5, 2)
        cues.append(
            SubtitleCue(
                index=idx,
                start_sec=start,
                end_sec=end,
                text=scene.subtitle_text.replace("\n", " ").strip(),
            )
        )
        cursor += dur
    return cues


def write_subtitles(script: GeneratedScript, total_audio_duration: float, out_dir: Path) -> Dict[str, Path]:
    """Write both .srt and styled .ass subtitle files."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cues = build_subtitle_cues(script, total_audio_duration)

    srt_lines: List[str] = []
    for cue in cues:
        srt_lines.append(f"{cue.index}\n{_fmt_srt_time(cue.start_sec)} --> {_fmt_srt_time(cue.end_sec)}\n{cue.text}\n")
    srt_path = out_dir / "subtitles.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    style_line = ASS_STYLE_MAP.get(script.category, ASS_STYLE_MAP["mythology"])
    ass_header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: 1080\n"
        "PlayResY: 1920\n"
        "WrapStyle: 2\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"{style_line}\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    ass_events = [
        f"Dialogue: 0,{_fmt_ass_time(c.start_sec)},{_fmt_ass_time(c.end_sec)},Default,,0,0,0,,{c.text}"
        for c in cues
    ]
    ass_path = out_dir / "subtitles.ass"
    ass_path.write_text(ass_header + "\n".join(ass_events) + "\n", encoding="utf-8")

    return {"srt": srt_path, "ass": ass_path}
