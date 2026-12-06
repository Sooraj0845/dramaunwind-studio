"""Free and open-source Hindi/Hinglish Voiceover (TTS) adapters."""

from __future__ import annotations

import asyncio
import importlib.util
import shutil
import subprocess
import sys
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from app.config import Settings
from app.db import Database


@dataclass
class VoiceoverResult:
    audio_path: Path
    duration_sec: float
    provider_used: str
    sample_rate: int
    warning: str = ""


def _wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        return round(frames / float(rate), 3) if rate else 0.0


def _convert_to_wav_with_ffmpeg(src_path: Path, dst_wav: Path, ffmpeg_exe: str) -> None:
    cmd = [
        ffmpeg_exe,
        "-y",
        "-i",
        str(src_path),
        "-ac",
        "1",
        "-ar",
        "24000",
        "-sample_fmt",
        "s16",
        str(dst_wav),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg audio conversion failed: {proc.stderr[-300:]}")


class PiperTTSAdapter:
    """Offline Piper TTS adapter (free ONNX Hindi voice models)."""

    name = "piper"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def synthesize(self, text: str, out_wav: Path) -> VoiceoverResult:
        model_path = Path(self.settings.piper_model_path)
        if not model_path.exists():
            raise FileNotFoundError(
                f"Piper Hindi ONNX model not found at {model_path}. Download hi_IN-rohan-medium.onnx from HuggingFace rhasspy/piper-voices."
            )
        piper_exe = self.settings.piper_exe_path or shutil.which("piper") or ""
        length_scale = max(0.7, min(1.4, 1.0 / max(self.settings.tts_speaking_rate, 0.5)))
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        if piper_exe:
            base_cmd = [piper_exe]
        elif importlib.util.find_spec("piper") is not None:
            base_cmd = [sys.executable, "-m", "piper"]
        else:
            raise FileNotFoundError("Piper executable not found on PATH and piper Python module not installed.")

        cmd = base_cmd + [
            "--model",
            str(model_path),
            "--length_scale",
            f"{length_scale:.2f}",
            "--output_file",
            str(out_wav),
        ]
        proc = subprocess.run(cmd, input=text, capture_output=True, text=True, encoding="utf-8", timeout=120)
        if proc.returncode != 0 or not out_wav.exists():
            raise RuntimeError(f"Piper TTS failed: {proc.stderr[-300:]}")
        return VoiceoverResult(
            audio_path=out_wav,
            duration_sec=_wav_duration(out_wav),
            provider_used=self.name,
            sample_rate=22050,
            warning="Piper Hindi voice is clear and offline, with modest emotional range.",
        )


class EdgeTTSAdapter:
    """Free Microsoft Edge neural Hindi TTS (no API key, subject to public endpoint availability)."""

    name = "edge_tts"

    def __init__(self, settings: Settings, ffmpeg_exe: str) -> None:
        self.settings = settings
        self.ffmpeg_exe = ffmpeg_exe

    def synthesize(self, text: str, out_wav: Path, voice: str = "hi-IN-MadhurNeural") -> VoiceoverResult:
        if importlib.util.find_spec("edge_tts") is None:
            raise RuntimeError("edge-tts package is not installed.")
        import edge_tts  # type: ignore

        pct = int(round((self.settings.tts_speaking_rate - 1.0) * 100))
        rate_str = f"+{pct}%" if pct >= 0 else f"{pct}%"
        tmp_mp3 = out_wav.with_suffix(".edge.mp3")
        out_wav.parent.mkdir(parents=True, exist_ok=True)

        async def _run() -> None:
            communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate_str)
            await communicate.save(str(tmp_mp3))

        asyncio.run(_run())
        _convert_to_wav_with_ffmpeg(tmp_mp3, out_wav, self.ffmpeg_exe)
        if tmp_mp3.exists():
            tmp_mp3.unlink()
        return VoiceoverResult(
            audio_path=out_wav,
            duration_sec=_wav_duration(out_wav),
            provider_used=self.name,
            sample_rate=24000,
        )


class WindowsSAPITTSAdapter:
    """Offline Windows System.Speech fallback (uses locally installed Windows voices)."""

    name = "windows_sapi"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def synthesize(self, text: str, out_wav: Path) -> VoiceoverResult:
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        rate_int = max(-4, min(4, int(round((self.settings.tts_speaking_rate - 1.0) * 10))))
        escaped_path = str(out_wav).replace("'", "''")
        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$hi = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'hi*' } | Select-Object -First 1; "
            "if ($hi) { $s.SelectVoice($hi.VoiceInfo.Name) }; "
            f"$s.Rate = {rate_int}; "
            f"$s.SetOutputToWaveFile('{escaped_path}'); "
            "$text = [Console]::In.ReadToEnd(); "
            "$s.Speak($text); "
            "$s.Dispose();"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            input=text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=90,
        )
        if proc.returncode != 0 or not out_wav.exists() or out_wav.stat().st_size < 1024:
            raise RuntimeError(f"Windows SAPI TTS failed: {proc.stderr[-300:]}")
        return VoiceoverResult(
            audio_path=out_wav,
            duration_sec=_wav_duration(out_wav),
            provider_used=self.name,
            sample_rate=22050,
            warning="Windows SAPI fallback used; install Hindi speech pack or Piper for authentic Hindi pronunciation.",
        )


class VoiceoverGenerator:
    """Dispatches voiceover generation across configured free TTS providers."""

    def __init__(self, settings: Settings, db: Database, ffmpeg_exe: str) -> None:
        self.settings = settings
        self.db = db
        self.ffmpeg_exe = ffmpeg_exe

    def generate(self, text: str, out_wav: Path, category: str = "mythology") -> VoiceoverResult:
        errors: List[str] = []
        edge_voice = "hi-IN-SwaraNeural" if category == "comedy" else "hi-IN-MadhurNeural"

        for provider in self.settings.tts_provider_order:
            try:
                if provider == "piper":
                    return PiperTTSAdapter(self.settings).synthesize(text, out_wav)
                if provider == "edge_tts":
                    return EdgeTTSAdapter(self.settings, self.ffmpeg_exe).synthesize(text, out_wav, voice=edge_voice)
                if provider == "windows_sapi":
                    return WindowsSAPITTSAdapter(self.settings).synthesize(text, out_wav)
            except Exception as exc:
                errors.append(f"{provider}: {exc}")
                self.db.log_event("WARN", "tts_generator", f"TTS provider {provider} unavailable", {"error": str(exc)})

        # Final local OS fallback attempt if not already tried
        if "windows_sapi" not in self.settings.tts_provider_order:
            try:
                return WindowsSAPITTSAdapter(self.settings).synthesize(text, out_wav)
            except Exception as exc:
                errors.append(f"windows_sapi: {exc}")

        raise RuntimeError("No working free TTS provider produced valid audio. Errors: " + " | ".join(errors))
