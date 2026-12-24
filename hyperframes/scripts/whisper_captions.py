"""Auto-caption any voiceover MP3/WAV into exact phrase + word timestamps using OpenAI Whisper."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List


def fmt_srt(sec: float) -> str:
    ms = max(0, int(round(sec * 1000)))
    return f"{ms // 3600000:02d}:{(ms // 60000) % 60:02d}:{(ms // 1000) % 60:02d},{ms % 1000:03d}"


def chunk_segments_to_phrases(result: Dict[str, Any], max_words: int = 8) -> List[Dict[str, Any]]:
    """Split Whisper output into punchy mobile-friendly phrase captions with word timings."""
    phrases: List[Dict[str, Any]] = []
    for seg in result.get("segments", []):
        words = seg.get("words") or []
        if words:
            cur: List[Dict[str, Any]] = []
            for w in words:
                txt = str(w.get("word", "")).strip()
                if not txt:
                    continue
                cur.append(
                    {
                        "word": txt,
                        "start": round(float(w.get("start", seg["start"])), 3),
                        "end": round(float(w.get("end", seg["end"])), 3),
                    }
                )
                ends_sentence = txt.endswith((".", "!", "?", "।", "—", "..."))
                if len(cur) >= max_words or (ends_sentence and len(cur) >= 3):
                    phrases.append(
                        {
                            "start": cur[0]["start"],
                            "end": max(cur[-1]["end"], cur[0]["start"] + 0.4),
                            "text": " ".join(x["word"] for x in cur),
                            "words": cur,
                        }
                    )
                    cur = []
            if cur:
                phrases.append(
                    {
                        "start": cur[0]["start"],
                        "end": max(cur[-1]["end"], cur[0]["start"] + 0.4),
                        "text": " ".join(x["word"] for x in cur),
                        "words": cur,
                    }
                )
        else:
            txt = str(seg.get("text", "")).strip()
            if txt:
                phrases.append(
                    {
                        "start": round(float(seg["start"]), 3),
                        "end": round(float(seg["end"]), 3),
                        "text": txt,
                        "words": [],
                    }
                )
    return phrases


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Whisper auto-captions JSON + SRT.")
    parser.add_argument("--audio", required=True, help="Path to voiceover MP3/WAV.")
    parser.add_argument("--model", default="small", help="Whisper model (tiny/base/small/medium).")
    parser.add_argument("--language", default="hi", help="Language code (e.g. hi, en).")
    parser.add_argument("--out-json", required=True)
    parser.add_argument("--out-srt", required=True)
    parser.add_argument("--max-words", type=int, default=8)
    args = parser.parse_args()

    audio_path = Path(args.audio)
    if not audio_path.exists():
        raise FileNotFoundError(f"Audio not found: {audio_path}")

    import whisper  # type: ignore

    print(f"Loading OpenAI Whisper model='{args.model}' (lang={args.language})...", flush=True)
    model = whisper.load_model(args.model)
    result = model.transcribe(
        str(audio_path),
        language=args.language,
        word_timestamps=True,
        fp16=False,
        verbose=False,
    )

    phrases = chunk_segments_to_phrases(result, max_words=args.max_words)
    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(
        json.dumps(
            {
                "language": result.get("language", args.language),
                "model": args.model,
                "count": len(phrases),
                "phrases": phrases,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    srt_lines = [
        f"{i}\n{fmt_srt(p['start'])} --> {fmt_srt(p['end'])}\n{p['text']}\n"
        for i, p in enumerate(phrases, 1)
    ]
    out_srt = Path(args.out_srt)
    out_srt.parent.mkdir(parents=True, exist_ok=True)
    out_srt.write_text("\n".join(srt_lines), encoding="utf-8")
    print(f"Whisper saved {len(phrases)} captions -> {out_json} & {out_srt}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
