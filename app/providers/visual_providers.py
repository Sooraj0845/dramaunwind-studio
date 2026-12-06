"""Free visual generation: 100% offline procedural cinema engine + optional ComfyUI / HF Free."""

from __future__ import annotations

import json
import math
import textwrap
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np

from app.config import Settings
from app.db import Database
from app.providers.script_providers import GeneratedScript, SceneSpec


WIDTH = 1080
HEIGHT = 1920
FPS = 30

STYLE_PALETTES: Dict[str, Dict[str, Tuple[int, int, int]]] = {
    "mythology": {
        "bg_top": (18, 28, 56),      # BGR deep temple amber-indigo
        "bg_bot": (10, 12, 24),
        "accent": (55, 175, 212),    # Brushed gold in BGR
        "particle": (80, 200, 255),  # Warm embers
    },
    "mystery": {
        "bg_top": (26, 22, 12),      # BGR cold noir teal
        "bg_bot": (8, 8, 12),
        "accent": (60, 60, 220),     # Crimson suspense
        "particle": (190, 180, 120), # Mist specks
    },
    "comedy": {
        "bg_top": (45, 35, 85),      # BGR vibrant coral-violet stage
        "bg_bot": (22, 18, 45),
        "accent": (50, 220, 255),    # Bright comic yellow
        "particle": (255, 210, 120), # Confetti glow
    },
    "science": {
        "bg_top": (42, 26, 10),      # BGR deep cyber navy
        "bg_bot": (8, 10, 18),
        "accent": (245, 215, 65),    # Electric cyan
        "particle": (255, 240, 140), # Starfield
    },
}


@dataclass
class SceneVisualAsset:
    scene_index: int
    clip_path: Path
    duration_sec: float
    provider_used: str


def _gradient_canvas(top_bgr: Tuple[int, int, int], bot_bgr: Tuple[int, int, int]) -> np.ndarray:
    y_ratio = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None, None]
    top = np.array(top_bgr, dtype=np.float32)[None, None, :]
    bot = np.array(bot_bgr, dtype=np.float32)[None, None, :]
    img = top * (1.0 - y_ratio) + bot * y_ratio
    return np.repeat(img, WIDTH, axis=1).astype(np.uint8)


def _apply_vignette(frame: np.ndarray, strength: float = 0.45) -> np.ndarray:
    y, x = np.ogrid[:HEIGHT, :WIDTH]
    cy, cx = HEIGHT / 2.0, WIDTH / 2.0
    dist = np.sqrt(((x - cx) / (WIDTH * 0.65)) ** 2 + ((y - cy) / (HEIGHT * 0.65)) ** 2)
    mask = np.clip(1.0 - strength * (dist ** 2), 0.35, 1.0).astype(np.float32)[:, :, None]
    return np.clip(frame.astype(np.float32) * mask, 0, 255).astype(np.uint8)


def _draw_centered_ascii_banner(
    frame: np.ndarray, text: str, y_center: int, color: Tuple[int, int, int], scale: float = 1.25
) -> None:
    """Render clean wrapped OpenCV header text (ASCII-safe for built-in Hershey fonts)."""
    ascii_safe = "".join(ch if 32 <= ord(ch) < 127 else " " for ch in text)
    ascii_safe = " ".join(ascii_safe.split()) or "DramaUnwind Studio"
    lines = textwrap.wrap(ascii_safe, width=24)[:3]
    for idx, line in enumerate(lines):
        (tw, th), _ = cv2.getTextSize(line, cv2.FONT_HERSHEY_DUPLEX, scale, 2)
        x = max(40, (WIDTH - tw) // 2)
        y = y_center + idx * (th + 22)
        cv2.putText(frame, line, (x + 3, y + 3), cv2.FONT_HERSHEY_DUPLEX, scale, (0, 0, 0), 5, cv2.LINE_AA)
        cv2.putText(frame, line, (x, y), cv2.FONT_HERSHEY_DUPLEX, scale, color, 2, cv2.LINE_AA)


class ProceduralCinemaEngine:
    """Generates vertical 1080x1920 genre-styled animated clips without paid GPUs or APIs."""

    name = "procedural_cinema"

    def render_scene_clip(
        self,
        category: str,
        scene: SceneSpec,
        out_mp4: Path,
        story_title: str,
        still_image_path: Path | None = None,
    ) -> SceneVisualAsset:
        palette = STYLE_PALETTES.get(category, STYLE_PALETTES["mythology"])
        total_frames = max(int(round(scene.duration_sec * FPS)), FPS)
        out_mp4.parent.mkdir(parents=True, exist_ok=True)

        base_img = None
        if still_image_path and still_image_path.exists():
            loaded = cv2.imread(str(still_image_path))
            if loaded is not None:
                base_img = cv2.resize(loaded, (WIDTH, HEIGHT), interpolation=cv2.INTER_CUBIC)

        if base_img is None:
            base_img = _gradient_canvas(palette["bg_top"], palette["bg_bot"])
        base_img = _apply_vignette(base_img, strength=0.5 if category == "mystery" else 0.35)

        rng = np.random.default_rng(seed=100 + scene.index * 37)
        num_particles = 40
        px = rng.integers(0, WIDTH, size=num_particles).astype(np.float32)
        py = rng.integers(0, HEIGHT, size=num_particles).astype(np.float32)
        pr = rng.integers(2, 6, size=num_particles)
        vy = rng.uniform(-2.6, -0.6, size=num_particles) if category == "mythology" else rng.uniform(0.6, 2.4, size=num_particles)

        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(out_mp4), fourcc, FPS, (WIDTH, HEIGHT))
        if not writer.isOpened():
            raise RuntimeError(f"OpenCV VideoWriter failed to open {out_mp4}")

        try:
            for f_idx in range(total_frames):
                t = f_idx / float(max(total_frames - 1, 1))

                # Motion zoom / pan transform for dynamic framing (avoids flat static slideshows)
                zoom = 1.0 + (0.09 * t if "out" not in scene.camera_motion else 0.09 * (1.0 - t))
                crop_w = int(WIDTH / zoom)
                crop_h = int(HEIGHT / zoom)
                dx = int(((WIDTH - crop_w) / 2) + math.sin(t * math.pi * 2) * 14) if "pan" in scene.camera_motion else (WIDTH - crop_w) // 2
                dy = (HEIGHT - crop_h) // 2
                if scene.camera_motion == "shake":
                    dx += int(math.sin(f_idx * 1.9) * 8)
                    dy += int(math.cos(f_idx * 2.3) * 8)
                dx = max(0, min(WIDTH - crop_w, dx))
                dy = max(0, min(HEIGHT - crop_h, dy))
                frame = cv2.resize(base_img[dy : dy + crop_h, dx : dx + crop_w], (WIDTH, HEIGHT), interpolation=cv2.INTER_LINEAR)

                # Category-specific atmospheric shader layer
                if category == "science":
                    for gx in range(0, WIDTH, 160):
                        cv2.line(frame, (gx, 0), (gx, HEIGHT), (70, 55, 20), 1)
                    scan_y = int((t * HEIGHT) % HEIGHT)
                    cv2.line(frame, (0, scan_y), (WIDTH, scan_y), palette["accent"], 2)
                elif category == "mythology":
                    glow_r = int(260 + 35 * math.sin(t * math.pi * 2))
                    cv2.circle(frame, (WIDTH // 2, int(HEIGHT * 0.38)), glow_r, palette["accent"], 2, cv2.LINE_AA)
                elif category == "comedy":
                    cx = int(WIDTH * (0.25 + 0.5 * abs(math.sin(t * math.pi))))
                    cv2.circle(frame, (cx, int(HEIGHT * 0.34)), 140, palette["accent"], 3, cv2.LINE_AA)
                elif category == "mystery":
                    cv2.rectangle(frame, (52, 160), (WIDTH - 52, HEIGHT - 280), palette["accent"], 2)

                # Particle overlay
                py = (py + vy) % HEIGHT
                for i in range(num_particles):
                    cv2.circle(frame, (int(px[i]), int(py[i])), int(pr[i]), palette["particle"], -1, cv2.LINE_AA)

                # Top branding & scene badge
                cv2.rectangle(frame, (60, 88), (WIDTH - 60, 148), (15, 15, 22), -1)
                cv2.rectangle(frame, (60, 88), (WIDTH - 60, 148), palette["accent"], 2)
                badge = f"DRAMAUNWIND STUDIO | {category.upper()} | SCENE {scene.index}"
                cv2.putText(frame, badge, (90, 128), cv2.FONT_HERSHEY_SIMPLEX, 0.78, palette["accent"], 2, cv2.LINE_AA)

                if scene.index == 1:
                    _draw_centered_ascii_banner(frame, story_title, int(HEIGHT * 0.43), (255, 255, 255), scale=1.2)
                else:
                    _draw_centered_ascii_banner(frame, scene.visual_prompt[:54], int(HEIGHT * 0.44), (235, 235, 240), scale=0.95)

                writer.write(frame)
        finally:
            writer.release()

        return SceneVisualAsset(
            scene_index=scene.index,
            clip_path=out_mp4,
            duration_sec=scene.duration_sec,
            provider_used=self.name,
        )

    def render_thumbnail(self, script: GeneratedScript, out_png: Path) -> Path:
        palette = STYLE_PALETTES.get(script.category, STYLE_PALETTES["mythology"])
        canvas = _gradient_canvas(palette["bg_top"], palette["bg_bot"])
        canvas = _apply_vignette(canvas, strength=0.45)
        cv2.rectangle(canvas, (45, 45), (WIDTH - 45, HEIGHT - 45), palette["accent"], 6)
        _draw_centered_ascii_banner(canvas, script.title, int(HEIGHT * 0.38), (255, 255, 255), scale=1.55)
        _draw_centered_ascii_banner(canvas, "Every Story Has Another Side.", int(HEIGHT * 0.62), palette["accent"], scale=1.05)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(out_png), canvas)
        return out_png


class HuggingFaceFreeImageAdapter:
    """Optional Hugging Face Serverless Inference free-tier image generator with strict quota cap."""

    name = "hf_free"

    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db

    def generate_image(self, prompt: str, out_png: Path) -> Path:
        if not self.settings.hf_api_token:
            raise RuntimeError("HF_API_TOKEN not configured.")
        if not self.db.check_and_increment_quota("hf_free", self.settings.hf_max_daily_requests):
            raise RuntimeError("Hugging Face free daily quota cap reached.")
        url = "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell"
        body = json.dumps({"inputs": f"{prompt}, vertical 9:16 composition, cinematic lighting"}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Authorization": f"Bearer {self.settings.hf_api_token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            out_png.parent.mkdir(parents=True, exist_ok=True)
            out_png.write_bytes(resp.read())
        return out_png


class VisualGenerator:
    """Builds vertical animated scene clips across free visual adapters."""

    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db
        self.procedural = ProceduralCinemaEngine()

    def generate_all_scenes(self, script: GeneratedScript, work_dir: Path) -> Tuple[List[SceneVisualAsset], Path]:
        clips: List[SceneVisualAsset] = []
        hf_adapter = HuggingFaceFreeImageAdapter(self.settings, self.db)

        for scene in script.scenes:
            still_path: Path | None = None
            for provider in self.settings.visual_provider_order:
                if provider == "hf_free" and self.settings.hf_api_token:
                    try:
                        candidate = work_dir / f"scene_{scene.index}_ai.png"
                        still_path = hf_adapter.generate_image(scene.visual_prompt, candidate)
                        break
                    except Exception as exc:
                        self.db.log_event("WARN", "visual_generator", "HF image skipped", {"error": str(exc)})
                elif provider == "procedural_cinema":
                    break

            clip_path = work_dir / f"scene_{scene.index}.mp4"
            clip = self.procedural.render_scene_clip(
                category=script.category,
                scene=scene,
                out_mp4=clip_path,
                story_title=script.title,
                still_image_path=still_path,
            )
            clips.append(clip)

        thumb_path = self.procedural.render_thumbnail(script, work_dir / "thumbnail.png")
        return clips, thumb_path
