"""Expressive Hindi Voiceover (TTS) adapters: Gemini Multi-Voice Emotional TTS, gTTS, Piper ONNX, Edge-TTS."""

from __future__ import annotations

import asyncio
import base64
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

from app.config import Settings
from app.data import EpisodeSpec
from app.db import Database
from app.providers.sharma_niwas_renderer import BeatTiming


CHARACTER_VOICE_PITCH: Dict[str, Tuple[float, float]] = {
    "Ramesh": (0.93, 1.03),
    "Seth": (0.88, 0.98),
    "Tripathi": (0.95, 1.02),
    "Iyer": (0.97, 1.04),
    "Pintu": (1.01, 1.06),
    "Raju": (1.03, 1.06),
    "Sunita": (1.08, 1.03),
    "Pinky": (1.12, 1.04),
    "Tanya": (1.09, 1.03),
    "Ria": (1.14, 1.06),
    "Dadi": (1.06, 0.96),
    "Golu": (1.22, 1.05),
    "Moti": (1.16, 1.05),
    "Aunty": (1.11, 1.04),
    "Narrator": (1.00, 1.02),
}

GEMINI_VOICE_CAST: Dict[str, Tuple[str, str]] = {
    "Ramesh": ("Charon", "a dramatic 45-year-old middle-class Indian father"),
    "Sunita": ("Aoede", "a warm, quick-witted 42-year-old Indian mother"),
    "Pintu": ("Puck", "an energetic 22-year-old Indian dreamer"),
    "Ria": ("Zephyr", "a sarcastic, lively 16-year-old Indian teenage girl"),
    "Golu": ("Leda", "an innocent, excited 8-year-old Indian boy"),
    "Dadi": ("Kore", "a witty, sharp-tongued 72-year-old Indian grandmother"),
    "Tripathi": ("Orus", "a pompous, self-important 55-year-old society secretary"),
    "Pinky": ("Despina", "a glamorous, overly dramatic 38-year-old Indian aunty"),
    "Tanya": ("Callirrhoe", "a smart, composed 21-year-old Indian CA student"),
    "Iyer": ("Fenrir", "a polite, logical 30-year-old South Indian software engineer"),
    "Raju": ("Umbriel", "a hurried, breathless 25-year-old Indian delivery boy"),
    "Moti": ("Algenib", "a playful cartoon narrator mimicking a cheeky street dog"),
    "Seth": ("Alnilam", "a deep, booming, swaggering 55-year-old rich builder"),
    "Aunty": ("Laomedeia", "a chatty, gossipy, excitable middle-aged Indian society neighbor"),
    "Narrator": ("Enceladus", "an engaging, high-energy Indian sitcom storyteller"),
}

EMOTION_DIRECTIONS: Dict[str, str] = {
    "shock": "with sudden shocked disbelief, wide-eyed surprise, and rising pitch",
    "steam": "angrily, loudly, and with comical exasperation",
    "sweat": "nervously, hurriedly, and slightly panicked",
    "smug": "playfully, smugly, and with a confident mischievous grin",
    "freeze": "with punchy comedic cliffhanger emphasis",
    "normal": "naturally, expressively, and conversationally",
}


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
        cleaned = cleaned.replace("।", ".").replace("॥", ".")
    return cleaned


class GeminiEmotionalTTSAdapter:
    """Google AI Studio Gemini TTS free-tier adapter with per-character voice + acting emotion."""

    name = "gemini_tts"

    def __init__(self, settings: Settings, db: Database, ffmpeg_exe: str) -> None:
        self.settings = settings
        self.db = db
        self.ffmpeg_exe = ffmpeg_exe

    def synthesize(
        self,
        text: str,
        out_wav: Path,
        speaker: str = "Narrator",
        reaction: str = "normal",
        persona_override: str = "",
    ) -> VoiceoverResult:
        if not self.settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY not configured.")
        if not self.db.check_and_increment_quota("gemini_tts", self.settings.gemini_tts_max_daily_requests):
            raise RuntimeError("Gemini TTS free daily quota cap reached (zero-budget guard).")

        voice_name, default_persona = GEMINI_VOICE_CAST.get(speaker, GEMINI_VOICE_CAST["Narrator"])
        persona = persona_override.strip() or default_persona
        emotion_cue = EMOTION_DIRECTIONS.get(reaction, EMOTION_DIRECTIONS["normal"])
        prompt = (
            f"Act as {persona} speaking authentic Indian Hindi {emotion_cue}. "
            f"Speak ONLY the exact dialogue line clearly with genuine dramatic emotion:\n{text}"
        )

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.settings.gemini_tts_model}:generateContent?key={self.settings.gemini_api_key}"
        )
        body = json.dumps(
            {
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {
                    "responseModalities": ["AUDIO"],
                    "speechConfig": {
                        "voiceConfig": {
                            "prebuiltVoiceConfig": {"voiceName": voice_name}
                        }
                    },
                },
            }
        ).encode("utf-8")
        payload = None
        last_err: Exception | None = None
        for attempt in range(2):
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                candidates = payload.get("candidates") or []
                if candidates and "content" in candidates[0]:
                    break
                last_err = RuntimeError("Gemini TTS response missing audio content")
            except urllib.error.HTTPError as exc:
                raise RuntimeError(f"Gemini TTS HTTP {exc.code}: stopped safely without billing.") from exc
            except Exception as exc:
                sanitized = str(exc).replace(self.settings.gemini_api_key, "***")
                last_err = RuntimeError(f"Gemini TTS failed: {sanitized}")
            if attempt == 0:
                time.sleep(2.0)

        if not payload or not (payload.get("candidates") or [{}])[0].get("content"):
            raise (last_err or RuntimeError("Gemini TTS failed"))

        part = payload["candidates"][0]["content"]["parts"][0]["inlineData"]
        raw_audio = base64.b64decode(part["data"])
        mime_type = str(part.get("mimeType", "audio/L16;rate=24000")).lower()

        out_wav.parent.mkdir(parents=True, exist_ok=True)
        raw_wav = out_wav.with_suffix(".gem_raw.wav")
        if raw_audio[:4] == b"RIFF":
            raw_wav.write_bytes(raw_audio)
        else:
            # Default Gemini TTS inline audio is signed 16-bit PCM mono at 24kHz
            sr = 24000
            if "rate=" in mime_type:
                try:
                    sr = int(mime_type.split("rate=")[1].split(";")[0].strip())
                except Exception:
                    sr = 24000
            with wave.open(str(raw_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(raw_audio)

        _convert_to_wav_with_ffmpeg(raw_wav, out_wav, self.ffmpeg_exe, speed=1.0)
        if raw_wav.exists():
            raw_wav.unlink()

        return VoiceoverResult(
            audio_path=out_wav,
            duration_sec=_wav_duration(out_wav),
            provider_used=self.name,
            sample_rate=24000,
        )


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
            raise FileNotFoundError(f"Piper Hindi ONNX model not found at {model_path}.")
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
        cmd = base_cmd + ["--model", str(model_path), "--length_scale", f"{length_scale:.2f}", "--output_file", str(raw_wav)]
        proc = subprocess.run(cmd, input=clean_text, capture_output=True, text=True, encoding="utf-8", timeout=120)
        if proc.returncode != 0 or not raw_wav.exists():
            raise RuntimeError(f"Piper TTS failed: {proc.stderr[-300:]}")
        _convert_to_wav_with_ffmpeg(raw_wav, out_wav, self.ffmpeg_exe, speed=1.0)
        if raw_wav.exists():
            raw_wav.unlink()
        return VoiceoverResult(audio_path=out_wav, duration_sec=_wav_duration(out_wav), provider_used=self.name, sample_rate=24000)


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
        return VoiceoverResult(audio_path=out_wav, duration_sec=_wav_duration(out_wav), provider_used=self.name, sample_rate=24000)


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
        return VoiceoverResult(audio_path=out_wav, duration_sec=_wav_duration(out_wav), provider_used=self.name, sample_rate=22050)


class VoiceoverGenerator:
    """Dispatches voiceover generation across configured free expressive Hindi TTS providers."""

    def __init__(self, settings: Settings, db: Database, ffmpeg_exe: str) -> None:
        self.settings = settings
        self.db = db
        self.ffmpeg_exe = ffmpeg_exe

    def generate(
        self,
        text: str,
        out_wav: Path,
        category: str = "mythology",
        speaker: str = "Narrator",
        reaction: str = "normal",
        persona_override: str = "",
    ) -> VoiceoverResult:
        errors: List[str] = []
        edge_voice = "hi-IN-SwaraNeural" if category == "comedy" else "hi-IN-MadhurNeural"

        for provider in self.settings.tts_provider_order:
            try:
                if provider == "gemini_tts":
                    res = GeminiEmotionalTTSAdapter(self.settings, self.db, self.ffmpeg_exe).synthesize(
                        text, out_wav, speaker=speaker, reaction=reaction, persona_override=persona_override
                    )
                    self.db.log_event("INFO", "tts_generator", f"Voiceover via Gemini Emotional TTS ({speaker})")
                    return res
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

    def _apply_character_voice(self, src_wav: Path, dst_wav: Path, speaker: str) -> float:
        pitch, speed = CHARACTER_VOICE_PITCH.get(speaker, (1.0, 1.02))
        tempo = max(0.55, min(1.8, speed / max(pitch, 0.6)))
        af = f"asetrate=24000*{pitch:.3f},aresample=24000,atempo={tempo:.3f},loudnorm=I=-15:TP=-1.5:LRA=9"
        cmd = [
            self.ffmpeg_exe, "-y", "-i", str(src_wav), "-af", af,
            "-ac", "1", "-ar", "24000", "-sample_fmt", "s16", str(dst_wav),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            raise RuntimeError(f"Character voice modulation failed: {proc.stderr[-250:]}")
        return _wav_duration(dst_wav)

    def _extract_flow_clip_audio(self, clip_path: Path, out_wav: Path) -> Optional[Tuple[float, float]]:
        """Extract audible native audio from a Flow AI MP4 clip, trimming leading and trailing dead silence."""
        probe = subprocess.run(
            [self.ffmpeg_exe, "-i", str(clip_path), "-af", "volumedetect,silencedetect=noise=-38dB:d=0.45", "-f", "null", "-"],
            capture_output=True,
            text=True,
            timeout=45,
        )
        stderr = probe.stderr or ""
        if "Audio:" not in stderr:
            return None
        dur_m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", stderr)
        clip_dur = (
            int(dur_m.group(1)) * 3600 + int(dur_m.group(2)) * 60 + float(dur_m.group(3))
            if dur_m
            else 0.0
        )
        max_m = re.search(r"max_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", stderr)
        max_db = float(max_m.group(1)) if max_m else -99.0
        if clip_dur <= 0.5 or max_db <= -45.0:
            return None

        trim_start = 0.0
        trim_end = clip_dur
        sil_starts = [float(x) for x in re.findall(r"silence_start:\s*(-?\d+(?:\.\d+)?)", stderr)]
        sil_ends = [float(x) for x in re.findall(r"silence_end:\s*(-?\d+(?:\.\d+)?)", stderr)]

        if sil_starts and sil_ends and sil_starts[0] <= 0.05 and sil_ends[0] <= min(1.5, clip_dur * 0.25):
            trim_start = max(0.0, sil_ends[0] - 0.08)

        if sil_starts and sil_ends and len(sil_ends) >= len(sil_starts) and sil_ends[-1] >= clip_dur - 0.2:
            if not (len(sil_starts) == 1 and sil_starts[0] <= 0.05 and sil_ends[0] < clip_dur - 0.2):
                trim_end = min(clip_dur, max(trim_start + 3.2, sil_starts[-1] + 0.30))
                trim_end = min(clip_dur, max(trim_end, trim_start + 1.0))

        duration = max(0.5, trim_end - trim_start)
        speed = max(0.85, min(1.35, float(getattr(self.settings, "flow_speed_multiplier", 1.10))))
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        # Apply -ss and -t before -i so trimming happens in source time before atempo speeds up the audio.
        cmd = [self.ffmpeg_exe, "-y"]
        if trim_start > 0.0:
            cmd.extend(["-ss", f"{trim_start:.3f}"])
        cmd.extend(["-t", f"{duration:.3f}", "-i", str(clip_path), "-vn"])
        if abs(speed - 1.0) > 0.01:
            cmd.extend(["-af", f"atempo={speed:.3f}"])
        cmd.extend(["-ac", "1", "-ar", "24000", "-sample_fmt", "s16", str(out_wav)])
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
        if proc.returncode != 0 or not out_wav.exists():
            return None
        return (_wav_duration(out_wav), round(trim_start, 3))

    def _try_native_flow_dialogue(
        self, episode: EpisodeSpec, work_dir: Path
    ) -> Optional[Tuple[VoiceoverResult, List[BeatTiming], float]]:
        """Use native synchronized Hindi dialogue + SFX directly from uploaded Flow AI clips when audible."""
        from app.providers.sharma_niwas_renderer import find_episode_flow_clip

        flow_dir = self.settings.flow_clips_dir
        beats = episode["beats"]
        clip_wavs: List[Path] = []
        raw_durs: List[float] = []
        trim_starts: List[float] = []
        lines_dir = work_dir / "lines"

        for idx, _beat in enumerate(beats, start=1):
            clip_p = find_episode_flow_clip(episode, idx, flow_dir)
            if clip_p is None:
                return None
            out_wav = lines_dir / f"flow_beat_{idx:02d}.wav"
            extracted = self._extract_flow_clip_audio(clip_p, out_wav)
            if extracted is None or extracted[0] <= 0.5:
                return None
            dur, start_trim = extracted
            clip_wavs.append(out_wav)
            raw_durs.append(dur)
            trim_starts.append(start_trim)

        # Fit comfortably within YouTube Shorts <= 60s cap without cutting speech
        raw_sum = sum(raw_durs)
        max_speech_budget = 58.0
        if raw_sum > max_speech_budget:
            ratio = max_speech_budget / raw_sum
            min_beat = min(3.0, max_speech_budget / max(len(raw_durs), 1))
            capped_durs = [max(min_beat, round(d * ratio, 2)) for d in raw_durs]
            capped_sum = sum(capped_durs)
            if capped_sum > max_speech_budget:
                scale_down = max_speech_budget / capped_sum
                capped_durs = [round(d * scale_down, 2) for d in capped_durs]
                if sum(capped_durs) > max_speech_budget:
                    excess = round(sum(capped_durs) - max_speech_budget, 2)
                    max_idx = max(range(len(capped_durs)), key=lambda i: capped_durs[i])
                    capped_durs[max_idx] = max(0.5, round(capped_durs[max_idx] - excess, 2))
        else:
            capped_durs = [round(d, 2) for d in raw_durs]

        sr = 24000
        chunks: List[bytes] = []
        timings: List[BeatTiming] = []
        cursor = 0.0
        for idx, (beat, wav_p, beat_dur, start_trim) in enumerate(
            zip(beats, clip_wavs, capped_durs, trim_starts), start=1
        ):
            with wave.open(str(wav_p), "rb") as wf:
                max_bytes = int(round(beat_dur * sr)) * 2
                frames = wf.readframes(wf.getnframes())[:max_bytes]
            actual_dur = round(len(frames) / 2.0 / sr, 2)
            timings.append(
                BeatTiming(
                    index=idx,
                    speaker=beat["speaker"],
                    hindi=beat["hindi"],
                    sfx=beat["sfx"],
                    reaction=beat["reaction"],
                    start_sec=round(cursor, 2),
                    end_sec=round(cursor + actual_dur, 2),
                    start_trim_sec=start_trim,
                )
            )
            chunks.append(frames)
            cursor += actual_dur

        # Tight 0.55s outro tail keeps viewers looping smoothly back to the opening hook
        freeze_tail = 0.55 if cursor <= 57.45 else round(max(0.0, min(0.55, 59.0 - cursor)), 2)
        if freeze_tail > 0.0:
            chunks.append(b"\x00" * (int(round(freeze_tail * sr)) * 2))
        total_dur = round(cursor + freeze_tail, 2)

        combined_wav = work_dir / "voiceover.wav"
        combined_wav.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(combined_wav), "wb") as out_wf:
            out_wf.setnchannels(1)
            out_wf.setsampwidth(2)
            out_wf.setframerate(sr)
            out_wf.writeframes(b"".join(chunks))

        self.db.log_event(
            "INFO",
            "tts_generator",
            f"Using native Flow AI dialogue audio + lip-sync for Ep {episode['ep']} ({len(beats)} clips, {total_dur}s)",
        )
        return (
            VoiceoverResult(
                audio_path=combined_wav,
                duration_sec=total_dur,
                provider_used="flow_native_audio",
                sample_rate=sr,
            ),
            timings,
            total_dur,
        )

    def synthesize_episode_dialogue(
        self, episode: EpisodeSpec, work_dir: Path, target_min_sec: float = 45.5, target_max_sec: float = 57.0
    ) -> Tuple[VoiceoverResult, List[BeatTiming], float]:
        """Use Flow AI native dialogue+SFX audio when uploaded with audio (unless force_tts_voiceover), else Gemini/gTTS."""
        force_tts = bool(episode.get("force_tts_voiceover", False)) if isinstance(episode, dict) else False
        native_flow = None if force_tts else self._try_native_flow_dialogue(episode, work_dir)
        if native_flow is not None:
            return native_flow

        tts_category = str(episode.get("tts_category", "comedy")) if isinstance(episode, dict) else "comedy"
        narrator_persona = str(episode.get("narrator_persona", "")) if isinstance(episode, dict) else ""
        lines_dir = work_dir / "lines"
        lines_dir.mkdir(parents=True, exist_ok=True)
        line_wavs: List[Path] = []
        raw_durs: List[float] = []
        used_provider = "unknown"

        for idx, beat in enumerate(episode["beats"], start=1):
            if idx > 1 and "gemini_tts" in self.settings.tts_provider_order and self.settings.gemini_api_key:
                # Pace free-tier Gemini TTS calls cleanly (~14 RPM max)
                time.sleep(4.2)
            raw_wav = lines_dir / f"line_{idx:02d}_raw.wav"
            styled_wav = lines_dir / f"line_{idx:02d}_{beat['speaker']}.wav"
            vo = self.generate(
                beat["hindi"],
                raw_wav,
                category=tts_category,
                speaker=beat["speaker"],
                reaction=beat["reaction"],
                persona_override=narrator_persona if beat["speaker"] == "Narrator" else "",
            )
            used_provider = vo.provider_used
            if vo.provider_used == "gemini_tts":
                shutil.copyfile(raw_wav, styled_wav)
                dur = vo.duration_sec
            else:
                dur = self._apply_character_voice(raw_wav, styled_wav, beat["speaker"])
            line_wavs.append(styled_wav)
            raw_durs.append(dur)

        speech_sum = sum(raw_durs)
        freeze_tail = 4.0
        desired_total = max(target_min_sec, min(target_max_sec, speech_sum + len(raw_durs) * 0.65 + freeze_tail))
        gap_budget = max(0.0, desired_total - speech_sum - freeze_tail)
        per_gap = min(2.8, max(0.28, gap_budget / max(len(raw_durs), 1)))
        remaining_pad = max(0.0, desired_total - speech_sum - freeze_tail - per_gap * len(raw_durs))
        freeze_tail = min(8.0, freeze_tail + remaining_pad)

        combined_wav = work_dir / "voiceover.wav"
        sr = 24000
        chunks: List[bytes] = []
        timings: List[BeatTiming] = []
        cursor = 0.0
        gap_bytes = b"\x00" * (int(round(per_gap * sr)) * 2)

        for idx, (beat, wav_p, line_dur) in enumerate(zip(episode["beats"], line_wavs, raw_durs), start=1):
            with wave.open(str(wav_p), "rb") as wf:
                frames = wf.readframes(wf.getnframes())
            start_s = round(cursor, 2)
            end_s = round(cursor + line_dur, 2)
            timings.append(
                BeatTiming(
                    index=idx,
                    speaker=beat["speaker"],
                    hindi=beat["hindi"],
                    sfx=beat["sfx"],
                    reaction=beat["reaction"],
                    start_sec=start_s,
                    end_sec=end_s,
                )
            )
            chunks.append(frames)
            chunks.append(gap_bytes)
            cursor += line_dur + (len(gap_bytes) / 2.0 / sr)

        tail_bytes = b"\x00" * (int(round(freeze_tail * sr)) * 2)
        chunks.append(tail_bytes)
        total_dur = round(cursor + freeze_tail, 2)

        with wave.open(str(combined_wav), "wb") as out_wf:
            out_wf.setnchannels(1)
            out_wf.setsampwidth(2)
            out_wf.setframerate(sr)
            out_wf.writeframes(b"".join(chunks))

        return (
            VoiceoverResult(
                audio_path=combined_wav,
                duration_sec=total_dur,
                provider_used=used_provider,
                sample_rate=sr,
            ),
            timings,
            total_dur,
        )
