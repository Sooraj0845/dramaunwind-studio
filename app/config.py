"""Configuration loader with strict zero-budget and security guards."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List


def _load_dotenv_simple(env_path: Path) -> None:
    """Load .env without requiring python-dotenv at import time."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def _split_csv(value: str) -> List[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass
class Settings:
    """Central runtime configuration loaded from environment variables."""

    root_dir: Path
    data_dir: Path
    db_path: Path
    output_dir: Path
    assets_dir: Path
    secrets_dir: Path

    dashboard_auth_token: str
    app_host: str
    app_port: int
    strict_zero_budget: bool

    script_provider_order: List[str] = field(default_factory=list)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_max_daily_requests: int = 40
    gemini_tts_model: str = "gemini-2.5-flash-preview-tts"
    gemini_tts_max_daily_requests: int = 60
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:3b"

    tts_provider_order: List[str] = field(default_factory=list)
    piper_exe_path: str = ""
    piper_model_path: str = ""
    tts_speaking_rate: float = 1.02

    visual_provider_order: List[str] = field(default_factory=list)
    flow_clips_dir: Path = Path("./assets/flow_clips")
    flow_speed_multiplier: float = 1.10
    ai_horde_api_key: str = "0000000000"
    comfyui_url: str = "http://127.0.0.1:8188"
    hf_api_token: str = ""
    hf_max_daily_requests: int = 15

    youtube_client_secrets_file: Path = Path("./.secrets/youtube_client_secret.json")
    youtube_token_file: Path = Path("./.secrets/youtube_token.json")
    youtube_client_secrets_json: str = ""
    youtube_token_json: str = ""
    youtube_channel_handle: str = "@dramaunwindstudio"
    youtube_default_timezone: str = "Asia/Kolkata"
    youtube_upload_as_private_scheduled: bool = True

    notify_webhook_url: str = ""

    @classmethod
    def from_env(cls, root_dir: Path | None = None) -> "Settings":
        base = (root_dir or Path(__file__).resolve().parent.parent).resolve()
        _load_dotenv_simple(base / ".env")

        def resolve_path(env_key: str, default_rel: str) -> Path:
            raw = os.environ.get(env_key, default_rel)
            p = Path(raw)
            return p if p.is_absolute() else (base / p).resolve()

        data_dir = resolve_path("DATA_DIR", "./data")
        db_path = resolve_path("DB_PATH", "./data/dramaunwind.db")
        output_dir = resolve_path("OUTPUT_DIR", "./data/renders")
        assets_dir = resolve_path("ASSETS_DIR", "./data/assets")
        secrets_dir = resolve_path("SECRETS_DIR", "./.secrets")

        strict_zero = os.environ.get("STRICT_ZERO_BUDGET", "true").lower() == "true"

        return cls(
            root_dir=base,
            data_dir=data_dir,
            db_path=db_path,
            output_dir=output_dir,
            assets_dir=assets_dir,
            secrets_dir=secrets_dir,
            dashboard_auth_token=os.environ.get("DASHBOARD_AUTH_TOKEN", ""),
            app_host=os.environ.get("APP_HOST", "127.0.0.1"),
            app_port=int(os.environ.get("APP_PORT", "8000")),
            strict_zero_budget=strict_zero,
            script_provider_order=_split_csv(
                os.environ.get("SCRIPT_PROVIDER_ORDER", "gemini_free,ollama,offline_template")
            ),
            gemini_api_key=os.environ.get("GEMINI_API_KEY", ""),
            gemini_model=os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"),
            gemini_max_daily_requests=int(os.environ.get("GEMINI_MAX_DAILY_REQUESTS", "40")),
            gemini_tts_model=os.environ.get("GEMINI_TTS_MODEL", "gemini-2.5-flash-preview-tts"),
            gemini_tts_max_daily_requests=int(os.environ.get("GEMINI_TTS_MAX_DAILY_REQUESTS", "60")),
            ollama_base_url=os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
            ollama_model=os.environ.get("OLLAMA_MODEL", "qwen2.5:3b"),
            tts_provider_order=_split_csv(
                os.environ.get("TTS_PROVIDER_ORDER", "gemini_tts,gtts,piper,edge_tts")
            ),
            piper_exe_path=os.environ.get("PIPER_EXE_PATH", ""),
            piper_model_path=str(resolve_path("PIPER_MODEL_PATH", "./data/models/piper/hi_IN-rohan-medium.onnx")),
            tts_speaking_rate=float(os.environ.get("TTS_SPEAKING_RATE", "1.02")),
            visual_provider_order=_split_csv(
                os.environ.get("VISUAL_PROVIDER_ORDER", "ai_horde,hf_free,animated_2d")
            ),
            flow_clips_dir=resolve_path("FLOW_CLIPS_DIR", "./assets/flow_clips"),
            flow_speed_multiplier=max(0.85, min(1.35, float(os.environ.get("FLOW_SPEED_MULTIPLIER", "1.10")))),
            ai_horde_api_key=os.environ.get("AI_HORDE_API_KEY", "0000000000"),
            comfyui_url=os.environ.get("COMFYUI_URL", "http://127.0.0.1:8188"),
            hf_api_token=os.environ.get("HF_API_TOKEN", ""),
            hf_max_daily_requests=int(os.environ.get("HF_MAX_DAILY_REQUESTS", "15")),
            youtube_client_secrets_file=resolve_path(
                "YOUTUBE_CLIENT_SECRETS_FILE", "./.secrets/youtube_client_secret.json"
            ),
            youtube_token_file=resolve_path(
                "YOUTUBE_TOKEN_FILE", "./.secrets/youtube_token.json"
            ),
            youtube_client_secrets_json=os.environ.get("YOUTUBE_CLIENT_SECRETS_JSON", ""),
            youtube_token_json=os.environ.get("YOUTUBE_TOKEN_JSON", ""),
            youtube_channel_handle=os.environ.get("YOUTUBE_CHANNEL_HANDLE", "@dramaunwindstudio"),
            youtube_default_timezone=os.environ.get("YOUTUBE_DEFAULT_TIMEZONE", "Asia/Kolkata"),
            youtube_upload_as_private_scheduled=os.environ.get(
                "YOUTUBE_UPLOAD_AS_PRIVATE_SCHEDULED", "true"
            ).lower()
            == "true",
            notify_webhook_url=os.environ.get("NOTIFY_WEBHOOK_URL", ""),
        )

    def ensure_directories(self) -> None:
        """Create required runtime directories safely."""
        for directory in (self.data_dir, self.output_dir, self.assets_dir, self.secrets_dir):
            directory.mkdir(parents=True, exist_ok=True)

    def public_summary(self) -> Dict[str, object]:
        """Return non-secret config status for the dashboard."""
        return {
            "strict_zero_budget": self.strict_zero_budget,
            "channel_handle": self.youtube_channel_handle,
            "timezone": self.youtube_default_timezone,
            "script_provider_order": self.script_provider_order,
            "gemini_configured": bool(self.gemini_api_key),
            "gemini_model": self.gemini_model,
            "ollama_base_url": self.ollama_base_url,
            "ollama_model": self.ollama_model,
            "tts_provider_order": self.tts_provider_order,
            "visual_provider_order": self.visual_provider_order,
            "hf_configured": bool(self.hf_api_token),
            "youtube_secrets_present": bool(
                self.youtube_client_secrets_json or self.youtube_client_secrets_file.exists()
            ),
            "youtube_authorized": bool(self.youtube_token_json or self.youtube_token_file.exists()),
            "dashboard_protected": bool(
                self.dashboard_auth_token and self.dashboard_auth_token != "change-me-to-a-long-random-secret"
            ),
        }
