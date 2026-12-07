"""Free Hindi Voiceover (TTS) adapters: gTTS (Indian Hindi), Piper ONNX, Edge-TTS, Windows SAPI."""

from __future__ import annotations

import asyncio
import importlib.util
import shutil
import subprocess
import sys
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import List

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


def _convert_to_wav_with_ffmpeg(src_path: Path, dst_wav: Path, ffmpeg_exe: str, speed: float = 1.0) -> None:
    tempo = max(0.8, min(1.3, speed))
    af = f"atempo={tempo:.2f},loudnorm=I=-16:TP=-1.5:LRA=11" if abs(tempo - 1.0) > 0.02 else "loudnorm=I=-16:TP=-1.5:LRA=11"
    cmd = [
        ffmpeg_exe,
        "-y",
        "-i",
        str(src_path),
        "-af",
        af,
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


def _prepare_hindi_tts_text(text: str, for_piper: bool = False) -> str:
    cleaned = " ".join(text.split())
    if for_piper:
        # Piper Hindi ONNX models pause cleanly on ASCII periods rather than danda
        cleaned = cleaned.replace("।", ".").replace("॥", ".")
    return cleaned


class GTTSAdapter:
    """Free Google Translate Indian Hindi TTS (no API key required)."""

    name = "gtts"

    def __init__(self, settings: Settings, ffmpeg_exe: str) -> None:
        self.settings = settings
        self.ffmpeg_exe = ffmpeg_exe

    def synthesize(self, text: str, out_wav: Path) -> VoiceoverResult:
        if importlib.util.find_spec("gtts") is None:
            raise RuntimeError("gTTS package is not installed.")
        from gtts import gTTS  # type: ignore

        clean_text = _prepare_hindi_tts_text(text, for_piper=False)
        tmp_mp3 = out_wav.with_suffix(".gtts.mp3")
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        tts = gTTS(text=clean_text, lang="hi", tld="co.in", slow=False)
        tts.save(str(tmp_mp3))
        _convert_to_wav_with_ffmpeg(tmp_mp3, out_wav, self.ffmpeg_exe, speed=self.settings.tts_speaking_rate)
        if tmp_mp3.exists():
            tmp_mp3.unlink()
        return VoiceoverResult(
            audio_path=out_wav,
            duration_sec=_wav_duration(out_wav),
            provider_used=self.name,
            sample_rate=24000,
        )


class PiperTTSAdapter:
    """Offline Piper TTS adapter (free ONNX Hindi voice models for Devanagari Hindi)."""

    name = "piper"

    def __init__(self, settings: Settings, ffmpeg_exe: str) -> None:
        self.settings = settings
        self.ffmpeg_exe = ffmpeg_exe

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

        raw_wav = out_wav.with_suffix(".piper_raw.wav")
        clean_text = _prepare_hindi_tts_text(text, for_piper=True)
        cmd = base_cmd + [
            "--model",
            str(model_path),
            "--length_scale",
            f"{length_scale:.2f}",
            "--output_file",
            str(raw_wav),
        ]
        proc = subprocess.run(cmd, input=clean_text, capture_output=True, text=True, encoding="utf-8", timeout=120)
        if proc.returncode != 0 or not raw_wav.exists():
            raise RuntimeError(f"Piper TTS failed: {proc.stderr[-300:]}")
        _convert_to_wav_with_ffmpeg(raw_wav, out_wav, self.ffmpeg_exe, speed=1.0)
        if raw_wav.exists():
            raw_wav.unlink()
        return VoiceoverResult(
            audio_path=out_wav,
            duration_sec=_wav_duration(out_wav),
            provider_used=self.name,
            sample_rate=24000,
            warning="Piper offline Hindi voice used.",
        )


class EdgeTTSAdapter:
    """Free Microsoft Edge neural Hindi TTS (subject to cloud IP availability)."""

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
        _convert_to_wav_with_ffmpeg(tmp_mp3, out_wav, self.ffmpeg_exe, speed=1.0)
        if tmp_mp3.exists():
            tmp_mp3.unlink()
        return VoiceoverResult(
            audio_path=out_wav,
            duration_sec=_wav_duration(out_wav),
            provider_used=self.name,
            sample_rate=24000,
        )


class WindowsSAPITTSAdapter:
    """Offline Windows System.Speech fallback."""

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
            warning="Windows SAPI fallback used.",
        )


class VoiceoverGenerator:
    """Dispatches voiceover generation across configured free Hindi TTS providers."""

    def __init__(self, settings: Settings, db: Database, ffmpeg_exe: str) -> None:
        self.settings = settings
        self.db = db
        self.ffmpeg_exe = ffmpeg_exe

    def generate(self, text: str, out_wav: Path, category: str = "mythology") -> VoiceoverResult:
        errors: List[str] = []
        edge_voice = "hi-IN-SwaraNeural" if category == "comedy" else "hi-IN-MadhurNeural"

        for provider in self.settings.tts_provider_order:
            try:
                if provider == "gtts":
                    res = GTTSAdapter(self.settings, self.ffmpeg_exe).synthesize(text, out_wav)
                    self.db.log_event("INFO", "tts_generator", "Voiceover generated via gTTS (Hindi India)")
                    return res
                if provider == "piper":
                    res = PiperTTSAdapter(self.settings, self.ffmpeg_exe).synthesize(text, out_wav)
                    self.db.log_event("INFO", "tts_generator", "Voiceover generated via Piper Hindi ONNX")
                    return res
                if provider == "edge_tts":
                    res = EdgeTTSAdapter(self.settings, self.ffmpeg_exe).synthesize(text, out_wav, voice=edge_voice)
                    self.db.log_event("INFO", "tts_generator", f"Voiceover generated via Edge-TTS ({edge_voice})")
                    return res
                if provider == "windows_sapi":
                    return WindowsSAPITTSAdapter(self.settings).synthesize(text, out_wav)
            except Exception as exc:
                errors.append(f"{provider}: {exc}")
                self.db.log_event("WARN", "tts_generator", f"TTS provider {provider} unavailable", {"error": str(exc)})

        if "windows_sapi" not in self.settings.tts_provider_order:
            try:
                return WindowsSAPITTSAdapter(self.settings).synthesize(text, out_wav)
            except Exception as exc:
                errors.append(f"windows_sapi: {exc}")

        raise RuntimeError("No working free TTS provider produced valid audio. Errors: " + " | ".join(errors))
