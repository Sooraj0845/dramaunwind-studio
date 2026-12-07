"""3D Pixar-Style AI + 2.5D Meme Motion Sitcom Animator for Sharma Niwas (1080x1920 9:16)."""

from __future__ import annotations

import math
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from app.config import Settings
from app.data import EpisodeSpec
from app.db import Database
from app.providers.visual_providers import AIHordeVisualAdapter, HuggingFaceFreeImageAdapter


WIDTH = 1080
HEIGHT = 1920
FPS = 30

CHARACTER_STYLES: Dict[str, Dict[str, object]] = {
    "Ramesh": {"color": (160, 165, 175), "role": "RAMESH (PAPA)"},
    "Sunita": {"color": (50, 215, 250), "role": "SUNITA (MAMA)"},
    "Pintu": {"color": (30, 145, 255), "role": "PINTU"},
    "Ria": {"color": (165, 205, 45), "role": "RIA"},
    "Golu": {"color": (250, 170, 65), "role": "GOLU"},
    "Dadi": {"color": (245, 245, 245), "role": "DADI (KAMLA)"},
    "Tripathi": {"color": (190, 240, 255), "role": "SEC. TRIPATHI"},
    "Pinky": {"color": (165, 110, 245), "role": "PINKY AUNTY"},
    "Tanya": {"color": (250, 175, 200), "role": "TANYA"},
    "Iyer": {"color": (95, 210, 85), "role": "MR. IYER"},
    "Raju": {"color": (85, 85, 250), "role": "RAJU BHAIYA"},
    "Moti": {"color": (70, 175, 235), "role": "MOTI"},
    "Seth": {"color": (60, 210, 255), "role": "SETH DHANRAJ"},
    "Narrator": {"color": (65, 200, 250), "role": "SHARMA NIWAS"},
}

CHARACTER_3D_PROMPTS: Dict[str, str] = {
    "Ramesh": "tall thin 45 year old Indian father with thick black moustache, round glasses, white half-sleeve shirt and grey trousers",
    "Sunita": "warm 42 year old Indian mother with round face, red bindi, flower in hair bun, bright yellow saree holding shiny steel tiffin dabba",
    "Pintu": "22 year old Indian guy with messy hair, light stubble, oversized bright orange hoodie, one earphone in ear",
    "Ria": "16 year old Indian teenage girl with side braid, round glasses on head, teal kurti holding smartphone",
    "Golu": "cute 8 year old Indian boy with round face, tiny tuft of hair, blue shirt, oversized schoolbag, playful grin",
    "Dadi": "tiny expressive 72 year old Indian grandmother in white saree with red border, spectacles on chain, steel chai cup",
    "Tripathi": "chubby 55 year old Indian society secretary in cream kurta and black jacket, tiny moustache, silver whistle around neck",
    "Pinky": "glamorous 38 year old Indian woman in shiny pink designer saree with sunglasses on head posing dramatically",
    "Tanya": "smart 21 year old Indian woman with neat bob cut, glasses, crisp white shirt carrying lavender book tote",
    "Iyer": "30 year old South Indian software engineer with curly hair, white shirt with green lanyard, small tilak, holding filter coffee cup",
    "Raju": "25 year old Indian delivery boy in bright red uniform and helmet carrying thermal bag",
    "Moti": "chubby golden-brown Indian street dog with one floppy ear and red collar looking mischievous",
    "Seth": "rich 55 year old Indian builder in white safari suit, thick gold chain and huge dark sunglasses",
    "Narrator": "lively Indian middle-class family comedy scene",
}

LOCATION_3D_PROMPTS: Dict[str, str] = {
    "gate": "outside 50 year old 3-story cream Indian apartment building with cracked plaster wall, green rooftop water tank, hanging clotheslines, morning sun",
    "living_room": "cozy colorful Indian middle-class living room with wooden sofa, ceiling fan, warm golden lighting",
    "terrace": "sunny Indian apartment rooftop terrace with green water tank, clotheslines, town skyline",
    "iyer_flat": "tidy techie Indian apartment desk with glowing laptop, sticky note, steaming filter coffee cup",
    "tripathi_flat": "classic Indian society secretary drawing room with sofa, plate of biscuits, framed notice board",
    "pinky_flat": "flashy colorful Indian apartment living room with fancy decor and bright cushions",
    "staircase": "vintage Indian apartment stairwell with painted cream walls and metal railing",
    "cafe": "cozy neighborhood Indian cafe table with coffee cups and menu cards",
    "compound": "open courtyard inside Indian residential society with potted plants and iron gate",
    "office": "bustling Indian government office desk stacked with tall paper file bundles and wall clock",
    "train": "colorful Indian railway platform and train compartment interior with steel tiffins",
    "wedding": "vibrant Indian wedding venue decorated with marigold flowers, fairy lights, festive colors",
    "cricket": "sunny Indian neighborhood cricket pitch with wooden wickets and joyful crowd",
    "mansion": "luxurious grand Indian bungalow living room with chandelier and marble floor",
    "courtroom": "dramatic Indian district courtroom with wooden witness box, judge bench, sunlight beams",
}


@dataclass
class BeatTiming:
    index: int
    speaker: str
    hindi: str
    sfx: str
    reaction: str
    start_sec: float
    end_sec: float


def _build_3d_pixar_prompts(episode: EpisodeSpec) -> Dict[int, str]:
    loc_desc = LOCATION_3D_PROMPTS.get(episode["location"], "colorful Indian apartment setting")
    prompts: Dict[int, str] = {}
    for idx, beat in enumerate(episode["beats"], start=1):
        char_desc = CHARACTER_3D_PROMPTS.get(beat["speaker"], CHARACTER_3D_PROMPTS["Narrator"])
        expr = {
            "shock": "hilarious wide-eyed jaw-drop shocked expression, dramatic lighting",
            "steam": "angry comical furious face, exaggerated cartoon reaction",
            "sweat": "nervous panicking comedic expression, sweat drop",
            "smug": "confident mischievous funny smirk",
            "freeze": "dramatic cinematic freeze-frame comedy pose",
        }.get(beat["reaction"], "expressive funny animated talking face")
        prompts[idx] = (
            f"3D Pixar Disney animated comedy movie still, {char_desc}, {expr}, "
            f"set in {loc_desc}, vibrant cinematic warm colors, detailed textures, vertical 9:16 framing"
        )
    return prompts


def _compute_audio_energy_envelope(voiceover_wav: Optional[Path], total_frames: int) -> np.ndarray:
    """Compute per-frame normalized audio amplitude (0..1) for live equalizer bars."""
    if not voiceover_wav or not voiceover_wav.exists():
        t = np.linspace(0, 20, total_frames)
        return np.abs(np.sin(t)) * 0.65
    try:
        with wave.open(str(voiceover_wav), "rb") as wf:
            pcm = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32)
        if pcm.size == 0:
            return np.zeros(total_frames, dtype=np.float32)
        chunk_size = max(1, pcm.size // total_frames)
        env = np.zeros(total_frames, dtype=np.float32)
        for i in range(total_frames):
            seg = pcm[i * chunk_size : (i + 1) * chunk_size]
            if seg.size > 0:
                env[i] = float(np.sqrt(np.mean(seg ** 2)))
        peak = float(np.percentile(env, 95)) or 1.0
        return np.clip(env / peak, 0.05, 1.0)
    except Exception:
        return np.full(total_frames, 0.4, dtype=np.float32)


def _sharpen_and_upscale(img_bgr: np.ndarray) -> np.ndarray:
    up = cv2.resize(img_bgr, (WIDTH, HEIGHT), interpolation=cv2.INTER_LANCZOS4)
    blur = cv2.GaussianBlur(up, (0, 0), 1.4)
    return cv2.addWeighted(up, 1.28, blur, -0.28, 0)


def _draw_anime_speed_lines(frame: np.ndarray, t: float, color: Tuple[int, int, int]) -> None:
    """Overlay dynamic manga/anime radial action lines around the outer frame."""
    cx, cy = WIDTH // 2, int(HEIGHT * 0.48)
    for k in range(28):
        ang = (k * (2 * math.pi / 28.0)) + math.sin(t * 16) * 0.04
        r_in = int(430 + 60 * ((k + int(t * 24)) % 3))
        r_out = 1180
        x1, y1 = int(cx + r_in * math.cos(ang)), int(cy + r_in * math.sin(ang))
        x2, y2 = int(cx + r_out * math.cos(ang)), int(cy + r_out * math.sin(ang))
        cv2.line(frame, (x1, y1), (x2, y2), color, 3 if k % 2 == 0 else 2, cv2.LINE_AA)


def _draw_fallback_rich_backdrop(episode: EpisodeSpec, speaker: str, t: float) -> np.ndarray:
    """Rich colorful gradient backdrop used only if offline (zero network)."""
    canvas = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
    top = np.array([195, 145, 75], dtype=np.float32)
    bot = np.array([35, 30, 55], dtype=np.float32)
    y_ratio = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None, None]
    canvas[:] = (top * (1.0 - y_ratio) + bot * y_ratio).astype(np.uint8)
    glow_r = int(280 + 35 * math.sin(t * 4))
    cv2.circle(canvas, (WIDTH // 2, int(HEIGHT * 0.44)), glow_r, (65, 200, 250), 4, cv2.LINE_AA)
    cv2.putText(canvas, speaker.upper(), (WIDTH // 2 - 160, int(HEIGHT * 0.46)), cv2.FONT_HERSHEY_DUPLEX, 2.1, (255, 255, 255), 4, cv2.LINE_AA)
    return canvas


def _fetch_episode_ai_images(
    episode: EpisodeSpec, work_dir: Path, settings: Optional[Settings], db: Optional[Database]
) -> Dict[int, Path]:
    if settings is None or db is None:
        return {}
    images: Dict[int, Path] = {}
    prompts = _build_3d_pixar_prompts(episode)

    for provider in settings.visual_provider_order:
        if provider == "ai_horde":
            try:
                batch = AIHordeVisualAdapter(settings, db).generate_prompts_batch(prompts, work_dir, timeout_sec=140.0)
                images.update(batch)
                if len(images) == len(prompts):
                    return images
            except Exception as exc:
                db.log_event("WARN", "sharma_visuals", "AI Horde batch skipped", {"error": str(exc)})
        elif provider == "hf_free" and settings.hf_api_token:
            hf = HuggingFaceFreeImageAdapter(settings, db)
            for idx, prompt in prompts.items():
                if idx in images:
                    continue
                try:
                    images[idx] = hf.generate_image(prompt, work_dir / f"scene_{idx}_hf.png")
                except Exception as exc:
                    db.log_event("WARN", "sharma_visuals", "HF image skipped", {"error": str(exc)})
    return images


def render_episode_visuals(
    episode: EpisodeSpec,
    timings: List[BeatTiming],
    total_duration_sec: float,
    out_mp4: Path,
    settings: Optional[Settings] = None,
    db: Optional[Database] = None,
    voiceover_wav: Optional[Path] = None,
) -> Path:
    """Render 1080x1920 3D Pixar-style animated episode with meme zooms, anime speed-lines & audio bars."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    ai_paths = _fetch_episode_ai_images(episode, out_mp4.parent, settings, db)

    # Load and upscale AI frames; reuse nearest AI frame if any single beat timed out
    upscaled_frames: Dict[int, np.ndarray] = {}
    for idx, p in sorted(ai_paths.items()):
        img = cv2.imread(str(p))
        if img is not None:
            upscaled_frames[idx] = _sharpen_and_upscale(img)

    fallback_img = next(iter(upscaled_frames.values()), None)
    total_frames = max(int(round(total_duration_sec * FPS)), FPS)
    energy_env = _compute_audio_energy_envelope(voiceover_wav, total_frames)
    freeze_start_sec = max(total_duration_sec - 4.0, timings[-1].start_sec + 1.0 if timings else total_duration_sec - 4.0)

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(out_mp4), fourcc, FPS, (WIDTH, HEIGHT))
    if not writer.isOpened():
        raise RuntimeError(f"OpenCV VideoWriter failed to open {out_mp4}")

    try:
        for f_idx in range(total_frames):
            cur_sec = f_idx / float(FPS)
            is_freeze = cur_sec >= freeze_start_sec

            active_beat = timings[-1]
            for bt in timings:
                if bt.start_sec <= cur_sec <= bt.end_sec:
                    active_beat = bt
                    break

            beat_len = max(0.5, active_beat.end_sec - active_beat.start_sec)
            bt_progress = min(1.0, max(0.0, (cur_sec - active_beat.start_sec) / beat_len))

            src_img = upscaled_frames.get(active_beat.index, fallback_img)
            if src_img is None:
                frame = _draw_fallback_rich_backdrop(episode, active_beat.speaker, cur_sec)
            else:
                # Dynamic 2.5D Ken Burns + punch-zoom on shock/boom beats
                if is_freeze:
                    zoom = 1.14
                    crop_w = int(WIDTH / zoom)
                    crop_h = int(HEIGHT / zoom)
                    dx = (WIDTH - crop_w) // 2
                    dy = (HEIGHT - crop_h) // 2
                else:
                    if active_beat.reaction == "shock" or active_beat.sfx in ("vine_boom", "glass_shatter"):
                        # Fast punch-in zoom!
                        zoom = 1.02 + 0.18 * (1.0 - (1.0 - bt_progress) ** 3)
                    elif active_beat.index % 2 == 0:
                        zoom = 1.14 - 0.10 * bt_progress
                    else:
                        zoom = 1.03 + 0.11 * bt_progress

                    crop_w = int(WIDTH / zoom)
                    crop_h = int(HEIGHT / zoom)
                    pan_dir = 1 if active_beat.index % 2 == 1 else -1
                    dx = int((WIDTH - crop_w) / 2 + pan_dir * (bt_progress - 0.5) * 32)
                    dy = int((HEIGHT - crop_h) / 2 + math.sin(bt_progress * math.pi) * 14)

                    if active_beat.reaction in ("shock", "steam") and bt_progress < 0.35:
                        dx += int(math.sin(f_idx * 2.7) * 14)
                        dy += int(math.cos(f_idx * 3.1) * 14)

                    dx = max(0, min(WIDTH - crop_w, dx))
                    dy = max(0, min(HEIGHT - crop_h, dy))
                frame = cv2.resize(src_img[dy : dy + crop_h, dx : dx + crop_w], (WIDTH, HEIGHT), interpolation=cv2.INTER_LINEAR)

            # Manga/Anime speed-lines on shock, boom, or whistle beats!
            if not is_freeze and (active_beat.reaction in ("shock", "steam") or active_beat.sfx in ("vine_boom", "whistle_blow", "glass_shatter")):
                _draw_anime_speed_lines(frame, cur_sec, (65, 215, 255) if active_beat.reaction == "shock" else (70, 70, 245))

            # Top dark translucent header bar for crisp visibility
            overlay = frame.copy()
            cv2.rectangle(overlay, (0, 0), (WIDTH, 215), (10, 12, 20), -1)
            cv2.addWeighted(overlay, 0.55, frame, 0.45, 0, frame)

            # Episode Badge
            cv2.rectangle(frame, (45, 52), (WIDTH - 45, 118), (22, 24, 34), -1)
            cv2.rectangle(frame, (45, 52), (WIDTH - 45, 118), (55, 195, 245), 3)
            cv2.putText(frame, f"SHARMA NIWAS  |  EP {episode['ep']:02d}  |  ARC {episode['arc']}", (85, 97), cv2.FONT_HERSHEY_DUPLEX, 0.92, (55, 195, 245), 2, cv2.LINE_AA)

            # Active Speaker Tag + Live Audio Equalizer Waveform Bars
            sp_style = CHARACTER_STYLES.get(active_beat.speaker, CHARACTER_STYLES["Narrator"])
            sp_color = sp_style["color"]  # type: ignore[assignment]
            sp_name = str(sp_style["role"])
            cv2.rectangle(frame, (45, 136), (520, 194), (20, 22, 32), -1)
            cv2.rectangle(frame, (45, 136), (520, 194), sp_color, 3)
            cv2.putText(frame, sp_name, (72, 176), cv2.FONT_HERSHEY_DUPLEX, 0.85, sp_color, 2, cv2.LINE_AA)

            amp = float(energy_env[f_idx]) if not is_freeze else 0.1
            for b_i in range(10):
                bx = 560 + b_i * 46
                bh = int(10 + 38 * amp * (0.55 + 0.45 * abs(math.sin(cur_sec * 16 + b_i * 0.8))))
                cv2.rectangle(frame, (bx, 188 - bh), (bx + 26, 188), sp_color, -1)

            # Freeze-frame high-contrast comic ending with "NEXT EPISODE" gold banner
            if is_freeze:
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                frame = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
                frame = cv2.convertScaleAbs(frame, alpha=1.18, beta=-12)
                cv2.rectangle(frame, (18, 18), (WIDTH - 18, HEIGHT - 18), (55, 195, 245), 10)
                cv2.rectangle(frame, (60, 250), (WIDTH - 60, 355), (18, 20, 30), -1)
                cv2.rectangle(frame, (60, 250), (WIDTH - 60, 355), (55, 195, 245), 4)
                cv2.putText(frame, "NEXT EPISODE COMING UP ->", (165, 318), cv2.FONT_HERSHEY_DUPLEX, 1.08, (55, 195, 245), 3, cv2.LINE_AA)

            writer.write(frame)
    finally:
        writer.release()

    return out_mp4


def render_episode_thumbnail(episode: EpisodeSpec, out_png: Path, hero_image: Optional[Path] = None) -> Path:
    """Create crisp 1080x1920 3D Pixar-style vertical episode thumbnail."""
    canvas = None
    if hero_image and hero_image.exists():
        loaded = cv2.imread(str(hero_image))
        if loaded is not None:
            canvas = _sharpen_and_upscale(loaded)
    if canvas is None:
        canvas = _draw_fallback_rich_backdrop(episode, f"EP {episode['ep']:02d}", 0.5)

    cv2.rectangle(canvas, (30, 30), (WIDTH - 30, HEIGHT - 30), (55, 195, 245), 8)
    cv2.rectangle(canvas, (65, 80), (WIDTH - 65, 190), (16, 18, 28), -1)
    cv2.rectangle(canvas, (65, 80), (WIDTH - 65, 190), (55, 195, 245), 4)
    cv2.putText(canvas, f"SHARMA NIWAS  EP {episode['ep']:02d}", (135, 152), cv2.FONT_HERSHEY_DUPLEX, 1.35, (55, 195, 245), 3, cv2.LINE_AA)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_png), canvas)
    return out_png
