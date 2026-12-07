"""Free AI Image + 2D/2.5D Animation Visual Engine (AI Horde, Hugging Face Free, Offline 2D Vector Animator)."""

from __future__ import annotations

import json
import math
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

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
        "bg_top": (35, 65, 130),      # Rich saffron-gold sky
        "bg_bot": (14, 18, 42),
        "accent": (65, 195, 245),     # Bright gold
        "secondary": (45, 125, 235),  # Temple amber
        "particle": (110, 220, 255),
    },
    "mystery": {
        "bg_top": (55, 42, 22),       # Deep midnight teal
        "bg_bot": (10, 12, 20),
        "accent": (90, 90, 245),      # Crimson alert
        "secondary": (190, 175, 100), # Misty cyan
        "particle": (210, 200, 145),
    },
    "comedy": {
        "bg_top": (125, 85, 55),      # Warm bright blue-violet stage
        "bg_bot": (50, 35, 95),
        "accent": (55, 225, 255),     # Bright comic yellow
        "secondary": (120, 175, 255), # Warm coral
        "particle": (255, 225, 135),
    },
    "science": {
        "bg_top": (85, 45, 15),       # Vibrant cosmic blue
        "bg_bot": (10, 14, 30),
        "accent": (255, 225, 70),     # Electric cyan
        "secondary": (240, 140, 60),  # Plasma blue
        "particle": (255, 245, 160),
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


def _apply_vignette(frame: np.ndarray, strength: float = 0.35) -> np.ndarray:
    y, x = np.ogrid[:HEIGHT, :WIDTH]
    cy, cx = HEIGHT / 2.0, WIDTH / 2.0
    dist = np.sqrt(((x - cx) / (WIDTH * 0.68)) ** 2 + ((y - cy) / (HEIGHT * 0.68)) ** 2)
    mask = np.clip(1.0 - strength * (dist ** 2), 0.45, 1.0).astype(np.float32)[:, :, None]
    return np.clip(frame.astype(np.float32) * mask, 0, 255).astype(np.uint8)


def _draw_2d_character(
    frame: np.ndarray,
    cx: int,
    cy: int,
    scale: float,
    shirt_bgr: Tuple[int, int, int],
    skin_bgr: Tuple[int, int, int],
    t: float,
    talking: bool = True,
    glasses: bool = False,
) -> None:
    """Draw an expressive 2D cartoon character with blinking eyes and talking mouth animation."""
    s = scale
    # Shoulders / torso
    cv2.ellipse(frame, (cx, int(cy + 145 * s)), (int(115 * s), int(125 * s)), 0, 180, 360, shirt_bgr, -1, cv2.LINE_AA)
    cv2.ellipse(frame, (cx, int(cy + 145 * s)), (int(115 * s), int(125 * s)), 0, 180, 360, (20, 20, 25), 3, cv2.LINE_AA)
    # Head
    bob_y = int(math.sin(t * math.pi * 4) * 6 * s)
    hy = cy + bob_y
    cv2.circle(frame, (cx, hy), int(78 * s), skin_bgr, -1, cv2.LINE_AA)
    cv2.circle(frame, (cx, hy), int(78 * s), (20, 20, 25), 3, cv2.LINE_AA)
    # Hair
    cv2.ellipse(frame, (cx, int(hy - 32 * s)), (int(76 * s), int(48 * s)), 0, 180, 360, (35, 30, 30), -1, cv2.LINE_AA)
    # Blinking eyes
    blink = (int(t * 30) % 45) < 3
    for ex in (cx - int(26 * s), cx + int(26 * s)):
        ey = int(hy - 8 * s)
        if blink:
            cv2.line(frame, (ex - int(10 * s), ey), (ex + int(10 * s), ey), (20, 20, 25), 3, cv2.LINE_AA)
        else:
            cv2.circle(frame, (ex, ey), int(11 * s), (255, 255, 255), -1, cv2.LINE_AA)
            cv2.circle(frame, (ex + 2, ey), int(6 * s), (25, 25, 35), -1, cv2.LINE_AA)
        if glasses:
            cv2.circle(frame, (ex, ey), int(18 * s), (210, 210, 230), 3, cv2.LINE_AA)
    if glasses:
        cv2.line(frame, (cx - int(8 * s), int(hy - 8 * s)), (cx + int(8 * s), int(hy - 8 * s)), (210, 210, 230), 3)
    # Animated mouth
    mouth_open = int((5 + 9 * abs(math.sin(t * math.pi * 10))) * s) if talking else int(4 * s)
    cv2.ellipse(frame, (cx, int(hy + 30 * s)), (int(18 * s), mouth_open), 0, 0, 360, (60, 45, 160), -1, cv2.LINE_AA)


def _draw_2d_environment(
    frame: np.ndarray, category: str, palette: Dict[str, Tuple[int, int, int]], t: float, scene_idx: int
) -> None:
    """Draw rich multi-layer 2D animated scenes tailored to each channel division."""
    if category == "mythology":
        # Radiant sun/halo & ancient temple silhouettes
        sun_y = int(HEIGHT * 0.34 - 20 * math.sin(t * math.pi))
        cv2.circle(frame, (WIDTH // 2, sun_y), 230, (40, 120, 210), -1, cv2.LINE_AA)
        cv2.circle(frame, (WIDTH // 2, sun_y), 170, palette["accent"], -1, cv2.LINE_AA)
        # Temple pillars & dome silhouette
        cv2.rectangle(frame, (0, HEIGHT - 520), (WIDTH, HEIGHT), (18, 16, 30), -1)
        for px in (150, 330, 750, 930):
            cv2.rectangle(frame, (px - 28, HEIGHT - 980), (px + 28, HEIGHT - 480), (28, 25, 45), -1)
            cv2.rectangle(frame, (px - 28, HEIGHT - 980), (px + 28, HEIGHT - 480), palette["accent"], 2)
        # Glowing diyas
        for dx in (240, 540, 840):
            flicker = int(14 + 6 * math.sin(t * 25 + dx))
            cv2.circle(frame, (dx, HEIGHT - 500), flicker + 18, (40, 140, 255), -1, cv2.LINE_AA)
            cv2.circle(frame, (dx, HEIGHT - 500), flicker, (160, 240, 255), -1, cv2.LINE_AA)
        # Heroic character silhouette
        _draw_2d_character(frame, WIDTH // 2, int(HEIGHT * 0.56), 1.5, (30, 85, 180), (95, 145, 215), t, talking=(scene_idx % 2 == 1))

    elif category == "mystery":
        # Misty mountain peaks & glowing moon
        cv2.circle(frame, (WIDTH - 230, 320), 115, (235, 240, 220), -1, cv2.LINE_AA)
        pts1 = np.array([[0, HEIGHT - 420], [280, 900], [580, 1180], [880, 830], [WIDTH, 1120], [WIDTH, HEIGHT], [0, HEIGHT]], np.int32)
        cv2.fillPoly(frame, [pts1], (20, 26, 38))
        # Clock tower or compass centerpiece
        cx, cy = WIDTH // 2, int(HEIGHT * 0.45)
        cv2.circle(frame, (cx, cy), 190, (25, 32, 48), -1, cv2.LINE_AA)
        cv2.circle(frame, (cx, cy), 190, palette["secondary"], 5, cv2.LINE_AA)
        angle = t * math.pi * (4 if scene_idx % 2 == 0 else 0.5)
        nx = int(cx + 145 * math.sin(angle))
        ny = int(cy - 145 * math.cos(angle))
        cv2.line(frame, (cx, cy), (nx, ny), palette["accent"], 6, cv2.LINE_AA)
        # Sweeping flashlight beam
        beam_x = int(WIDTH * (0.2 + 0.6 * (0.5 + 0.5 * math.sin(t * math.pi * 2))))
        overlay = frame.copy()
        beam = np.array([[WIDTH // 2, HEIGHT - 150], [beam_x - 240, 350], [beam_x + 240, 350]], np.int32)
        cv2.fillPoly(overlay, [beam], (120, 150, 160))
        cv2.addWeighted(overlay, 0.16, frame, 0.84, 0, frame)

    elif category == "comedy":
        # Warm colorful living room / stage backdrop + 2 animated characters
        cv2.rectangle(frame, (0, HEIGHT - 560), (WIDTH, HEIGHT), (65, 50, 115), -1)
        cv2.rectangle(frame, (110, 280), (430, 560), (210, 230, 245), -1)
        cv2.rectangle(frame, (110, 280), (430, 560), palette["accent"], 6)
        _draw_2d_character(frame, int(WIDTH * 0.32), int(HEIGHT * 0.56), 1.45, (60, 150, 245), (145, 185, 235), t, talking=(scene_idx % 2 == 1))
        _draw_2d_character(frame, int(WIDTH * 0.70), int(HEIGHT * 0.54), 1.45, (180, 95, 220), (160, 195, 235), t + 0.3, talking=(scene_idx % 2 == 0), glasses=True)

    else:  # science
        # Glowing planet Earth + animated satellites + digital grid
        for gx in range(0, WIDTH, 120):
            cv2.line(frame, (gx, 0), (gx, HEIGHT), (45, 35, 18), 1)
        for gy in range(0, HEIGHT, 120):
            cv2.line(frame, (0, gy), (WIDTH, gy), (45, 35, 18), 1)
        cx, cy = WIDTH // 2, int(HEIGHT * 0.44)
        cv2.circle(frame, (cx, cy), 255, (180, 110, 30), -1, cv2.LINE_AA)
        cv2.circle(frame, (cx, cy), 220, (220, 155, 45), -1, cv2.LINE_AA)
        cv2.ellipse(frame, (cx, cy), (380, 115), 22, 0, 360, palette["accent"], 4, cv2.LINE_AA)
        sat_ang = t * math.pi * 2
        sx = int(cx + 360 * math.cos(sat_ang))
        sy = int(cy + 110 * math.sin(sat_ang))
        cv2.circle(frame, (sx, sy), 18, (255, 255, 255), -1, cv2.LINE_AA)


class AIHordeVisualAdapter:
    """Free volunteer Stable Diffusion cluster (https://aihorde.net, anonymous key 0000000000)."""

    name = "ai_horde"
    base_url = "https://aihorde.net/api/v2"

    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db

    def generate_prompts_batch(
        self, prompts: Dict[int, str], work_dir: Path, timeout_sec: float = 135.0
    ) -> Dict[int, Path]:
        """Submit paced portrait image requests (avoids 429) and poll concurrently."""
        api_key = (self.settings.ai_horde_api_key or "0000000000").strip()
        hdrs = {
            "apikey": api_key,
            "Client-Agent": "DramaUnwindStudio:2.5:automation",
            "Content-Type": "application/json",
            "User-Agent": "DramaUnwindStudio/2.5",
        }
        submitted: Dict[int, str] = {}
        for idx, (sc_idx, raw_prompt) in enumerate(prompts.items()):
            if idx > 0:
                time.sleep(1.2)
            payload = json.dumps(
                {
                    "prompt": f"{raw_prompt[:880]} ### blurry, ugly, deformed, watermark, text, words, signature, lowres, extra limbs",
                    "params": {"width": 448, "height": 704, "steps": 22, "n": 1},
                    "nsfw": False,
                    "r2": True,
                }
            ).encode("utf-8")
            for attempt in range(2):
                req = urllib.request.Request(f"{self.base_url}/generate/async", data=payload, headers=hdrs, method="POST")
                try:
                    res = json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))
                    if res.get("id"):
                        submitted[sc_idx] = res["id"]
                    break
                except Exception as exc:
                    if "429" in str(exc) and attempt == 0:
                        time.sleep(3.5)
                        continue
                    self.db.log_event("WARN", "ai_horde", f"Submit skipped for scene {sc_idx}", {"error": str(exc)})
                    break

        results: Dict[int, Path] = {}
        pending = dict(submitted)
        deadline = time.time() + timeout_sec
        while pending and time.time() < deadline:
            time.sleep(5)
            for sc_idx, gid in list(pending.items()):
                try:
                    chk = json.loads(
                        urllib.request.urlopen(
                            urllib.request.Request(f"{self.base_url}/generate/check/{gid}", headers={"User-Agent": "DramaUnwindStudio/2.5"}),
                            timeout=15,
                        ).read().decode("utf-8")
                    )
                    if chk.get("faulted"):
                        pending.pop(sc_idx, None)
                        continue
                    if chk.get("done"):
                        st = json.loads(
                            urllib.request.urlopen(
                                urllib.request.Request(f"{self.base_url}/generate/status/{gid}", headers={"User-Agent": "DramaUnwindStudio/2.5"}),
                                timeout=20,
                            ).read().decode("utf-8")
                        )
                        gens = st.get("generations") or []
                        if gens and gens[0].get("img"):
                            img_bytes = urllib.request.urlopen(
                                urllib.request.Request(gens[0]["img"], headers={"User-Agent": "DramaUnwindStudio/2.5"}),
                                timeout=30,
                            ).read()
                            out_webp = work_dir / f"scene_{sc_idx}_horde.webp"
                            out_webp.parent.mkdir(parents=True, exist_ok=True)
                            out_webp.write_bytes(img_bytes)
                            results[sc_idx] = out_webp
                        pending.pop(sc_idx, None)
                except Exception:
                    continue
        return results

    def generate_scene_images(self, script: GeneratedScript, work_dir: Path) -> Dict[int, Path]:
        style_prefix = {
            "mythology": "epic 3d pixar disney animation style, indian mythology cinematic lighting, rich gold warm glow, vertical portrait, ",
            "mystery": "atmospheric 3d pixar animation mystery style, moody volumetric fog, dramatic cinematic lighting, vertical portrait, ",
            "comedy": "3d pixar disney animated comedy movie still, expressive cartoon faces, vibrant warm lighting, colorful indian setting, vertical portrait, ",
            "science": "futuristic 3d pixar sci-fi animation style, vibrant cosmic lighting, ultra detailed, vertical portrait, ",
        }.get(script.category, "3d pixar animation style, ")

        prompts = {scene.index: f"{style_prefix}{scene.visual_prompt}" for scene in script.scenes}
        return self.generate_prompts_batch(prompts, work_dir)


class HuggingFaceFreeImageAdapter:
    """Optional Hugging Face Serverless Inference free-tier image generator."""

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
            headers={"Authorization": f"Bearer {self.settings.hf_api_token}", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            out_png.parent.mkdir(parents=True, exist_ok=True)
            out_png.write_bytes(resp.read())
        return out_png


class Animated2DSceneEngine:
    """Renders 1080x1920 2.5D Ken Burns AI scenes or multi-layer 2D animated character scenes."""

    name = "animated_2d"

    def render_scene_clip(
        self,
        category: str,
        scene: SceneSpec,
        out_mp4: Path,
        story_title: str,
        still_image_path: Optional[Path] = None,
        provider_label: str = "animated_2d",
    ) -> SceneVisualAsset:
        palette = STYLE_PALETTES.get(category, STYLE_PALETTES["mythology"])
        total_frames = max(int(round(scene.duration_sec * FPS)), FPS)
        out_mp4.parent.mkdir(parents=True, exist_ok=True)

        ai_base: Optional[np.ndarray] = None
        if still_image_path and still_image_path.exists():
            loaded = cv2.imread(str(still_image_path))
            if loaded is not None:
                ai_base = cv2.resize(loaded, (WIDTH, HEIGHT), interpolation=cv2.INTER_LANCZOS4)
                ai_base = _apply_vignette(ai_base, strength=0.35 if category == "mystery" else 0.22)

        static_bg = _gradient_canvas(palette["bg_top"], palette["bg_bot"]) if ai_base is None else None
        rng = np.random.default_rng(seed=100 + scene.index * 37)
        num_particles = 36
        px = rng.integers(0, WIDTH, size=num_particles).astype(np.float32)
        py = rng.integers(0, HEIGHT, size=num_particles).astype(np.float32)
        pr = rng.integers(2, 6, size=num_particles)
        vy = rng.uniform(-2.8, -0.8, size=num_particles) if category == "mythology" else rng.uniform(0.7, 2.4, size=num_particles)

        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(out_mp4), fourcc, FPS, (WIDTH, HEIGHT))
        if not writer.isOpened():
            raise RuntimeError(f"OpenCV VideoWriter failed to open {out_mp4}")

        try:
            for f_idx in range(total_frames):
                t = f_idx / float(max(total_frames - 1, 1))
                if ai_base is not None:
                    # 2.5D Ken Burns zoom & smooth pan over AI-generated illustration
                    zoom = 1.02 + (0.10 * t if "out" not in scene.camera_motion else 0.10 * (1.0 - t))
                    crop_w = int(WIDTH / zoom)
                    crop_h = int(HEIGHT / zoom)
                    dx = int(((WIDTH - crop_w) / 2) + math.sin(t * math.pi * 2) * 18) if "pan" in scene.camera_motion else (WIDTH - crop_w) // 2
                    dy = (HEIGHT - crop_h) // 2
                    if scene.camera_motion == "shake":
                        dx += int(math.sin(f_idx * 2.1) * 9)
                        dy += int(math.cos(f_idx * 2.5) * 9)
                    dx = max(0, min(WIDTH - crop_w, dx))
                    dy = max(0, min(HEIGHT - crop_h, dy))
                    frame = cv2.resize(ai_base[dy : dy + crop_h, dx : dx + crop_w], (WIDTH, HEIGHT), interpolation=cv2.INTER_LINEAR)
                else:
                    frame = static_bg.copy()
                    _draw_2d_environment(frame, category, palette, t, scene.index)

                # Floating atmospheric particles for motion depth
                py = (py + vy) % HEIGHT
                for i in range(num_particles):
                    cv2.circle(frame, (int(px[i]), int(py[i])), int(pr[i]), palette["particle"], -1, cv2.LINE_AA)

                # Subtle top channel pill (never covers the artwork in the middle!)
                cv2.rectangle(frame, (55, 72), (WIDTH - 55, 132), (12, 14, 22), -1)
                cv2.rectangle(frame, (55, 72), (WIDTH - 55, 132), palette["accent"], 2)
                badge = f"DRAMAUNWIND STUDIO  |  {category.upper()}"
                cv2.putText(frame, badge, (92, 113), cv2.FONT_HERSHEY_SIMPLEX, 0.85, palette["accent"], 2, cv2.LINE_AA)
                writer.write(frame)
        finally:
            writer.release()

        return SceneVisualAsset(
            scene_index=scene.index,
            clip_path=out_mp4,
            duration_sec=scene.duration_sec,
            provider_used=provider_label,
        )

    def render_thumbnail(self, script: GeneratedScript, out_png: Path, hero_image: Optional[Path] = None) -> Path:
        palette = STYLE_PALETTES.get(script.category, STYLE_PALETTES["mythology"])
        if hero_image and hero_image.exists():
            loaded = cv2.imread(str(hero_image))
            canvas = cv2.resize(loaded, (WIDTH, HEIGHT), interpolation=cv2.INTER_LANCZOS4) if loaded is not None else _gradient_canvas(palette["bg_top"], palette["bg_bot"])
        else:
            canvas = _gradient_canvas(palette["bg_top"], palette["bg_bot"])
            _draw_2d_environment(canvas, script.category, palette, 0.25, 1)
        canvas = _apply_vignette(canvas, strength=0.35)
        cv2.rectangle(canvas, (40, 40), (WIDTH - 40, HEIGHT - 40), palette["accent"], 6)
        cv2.putText(canvas, "DRAMAUNWIND STUDIO", (180, 140), cv2.FONT_HERSHEY_DUPLEX, 1.35, palette["accent"], 3, cv2.LINE_AA)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(out_png), canvas)
        return out_png


# Backward-compatible alias for existing imports
ProceduralCinemaEngine = Animated2DSceneEngine


class VisualGenerator:
    """Produces AI-generated vertical visuals with 2.5D motion or 2D vector animation fallback."""

    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db
        self.animator = Animated2DSceneEngine()

    def generate_all_scenes(self, script: GeneratedScript, work_dir: Path) -> Tuple[List[SceneVisualAsset], Path]:
        ai_images: Dict[int, Path] = {}
        provider_tags: Dict[int, str] = {}

        for provider in self.settings.visual_provider_order:
            if provider == "ai_horde":
                try:
                    batch = AIHordeVisualAdapter(self.settings, self.db).generate_scene_images(script, work_dir)
                    for sc_idx, img_path in batch.items():
                        ai_images[sc_idx] = img_path
                        provider_tags[sc_idx] = "ai_horde+2.5d"
                    if len(ai_images) == len(script.scenes):
                        break
                except Exception as exc:
                    self.db.log_event("WARN", "visual_generator", "AI Horde skipped", {"error": str(exc)})
            elif provider == "hf_free" and self.settings.hf_api_token:
                hf = HuggingFaceFreeImageAdapter(self.settings, self.db)
                for scene in script.scenes:
                    if scene.index in ai_images:
                        continue
                    try:
                        out_png = work_dir / f"scene_{scene.index}_hf.png"
                        ai_images[scene.index] = hf.generate_image(scene.visual_prompt, out_png)
                        provider_tags[scene.index] = "hf_free+2.5d"
                    except Exception as exc:
                        self.db.log_event("WARN", "visual_generator", "HF image skipped", {"error": str(exc)})

        clips: List[SceneVisualAsset] = []
        for scene in script.scenes:
            still = ai_images.get(scene.index)
            label = provider_tags.get(scene.index, "animated_2d")
            clip = self.animator.render_scene_clip(
                category=script.category,
                scene=scene,
                out_mp4=work_dir / f"scene_{scene.index}.mp4",
                story_title=script.title,
                still_image_path=still,
                provider_label=label,
            )
            clips.append(clip)

        hero = ai_images.get(1) or next(iter(ai_images.values()), None)
        thumb_path = self.animator.render_thumbnail(script, work_dir / "thumbnail.png", hero_image=hero)
        return clips, thumb_path
