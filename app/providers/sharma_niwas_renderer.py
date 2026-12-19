"""3D Pixar-Style AI + Google Flow AI Video Clip + 2.5D Meme Motion Sitcom Animator (1080x1920 9:16)."""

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
    "Aunty": {"color": (195, 130, 240), "role": "NEIGHBOR AUNTY"},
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
    "Aunty": "gossipy 48 year old Indian neighbor woman in bright green printed saree leaning over a balcony with wide curious eyes",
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
    start_trim_sec: float = 0.0


SFX_FLOW_CUES: Dict[str, str] = {
    "whoosh": "funny cartoon whoosh swoosh sound effect",
    "ba_dum_tss": "comedic ba-dum-tss drum rimshot meme sound effect",
    "vine_boom": "dramatic comedy vine boom bass impact meme sound effect",
    "ding_idea": "bright cartoon ding lightbulb chime sound effect",
    "sweat": "nervous cartoon gulp and comical sweat drop sound effect",
    "dog_bark": "playful Indian street dog barking bhau bhau sound effect",
    "record_scratch": "sudden comedy vinyl record scratch freeze sound effect",
    "sad_trombone": "funny wah-wah-wah sad trombone meme sound effect",
    "dun_dun_dun": "dramatic dun-dun-dun suspense sting meme sound effect",
    "whistle_blow": "sharp comedic referee whistle blow sound effect",
    "steam": "cartoon boiling tea-kettle steam hiss anger sound effect",
    "shock": "hilarious cartoon jaw-drop gasp sting sound effect",
    "glass_shatter": "funny cartoon glass shatter crash sound effect",
    "none": "natural subtle ambient room sound",
}


def build_anime_flow_prompts(episode: EpisodeSpec) -> Dict[int, Dict[str, str]]:
    """Build 2D hand-drawn anime comedy prompts (0-credit Nano Banana 2.1 keyframe + Video -> Ingredients)."""
    loc_desc = LOCATION_3D_PROMPTS.get(episode["location"], "colorful Indian apartment setting")
    prompts: Dict[int, Dict[str, str]] = {}
    for idx, beat in enumerate(episode["beats"], start=1):
        char_desc = CHARACTER_3D_PROMPTS.get(beat["speaker"], CHARACTER_3D_PROMPTS["Narrator"])
        anime_reaction = {
            "shock": "popped shocked anime eyes, dramatic jaw-drop, comedic shock lines",
            "steam": "comical furious anime face, forehead anger vein, puffing steam",
            "sweat": "nervous panicking anime face, forehead sweat drop",
            "smug": "confident mischievous anime smirk, sparkling eyes",
            "freeze": "dramatic anime comedy cliffhanger freeze pose",
        }.get(beat["reaction"], "expressive lively 2D anime talking face")
        keyframe_prompt = (
            f"Hand-drawn 2D anime comedy illustration, clean 2D cel shading, crisp dark ink linework, "
            f"warm Indian household palette, {char_desc}, {anime_reaction}, "
            f"set in {loc_desc}, vibrant colors, 9:16 vertical anime frame"
        )
        speaker_label = "An energetic Indian comedy narrator" if beat["speaker"] == "Narrator" else beat["speaker"]
        sfx_cue = SFX_FLOW_CUES.get(beat["sfx"], "natural subtle comedy sound effect")
        video_prompt = (
            f"2D anime comedy animation with Hindi lip-sync dialogue. "
            f'{speaker_label} speaks expressively in emotional conversational Hindi: "{beat["hindi"]}". '
            f"Clean 2D anime lines, exaggerated anime reactions, {sfx_cue}, clear character voice, no background music."
        )
        prompts[idx] = {
            "keyframe_prompt": keyframe_prompt,
            "video_prompt": video_prompt,
        }
    return prompts


def build_3d_pixar_prompts(episode: EpisodeSpec, include_dialogue: bool = True) -> Dict[int, str]:
    """Build consistent 3D Pixar / Flow AI vertical prompts with native Hindi dialogue and meme SFX."""
    loc_desc = LOCATION_3D_PROMPTS.get(episode["location"], "colorful Indian apartment setting")
    prompts: Dict[int, str] = {}
    for idx, beat in enumerate(episode["beats"], start=1):
        char_desc = CHARACTER_3D_PROMPTS.get(beat["speaker"], CHARACTER_3D_PROMPTS["Narrator"])
        expr = {
            "shock": "hilarious wide-eyed jaw-drop shocked expression, dramatic lighting",
            "steam": "angry comical furious face, exaggerated cartoon reaction",
            "sweat": "nervous panicking comedic expression, sweat drop",
            "smug": "confident mischievous funny smirk",
            "freeze": "dramatic cinematic comedy cliffhanger pose",
        }.get(beat["reaction"], "expressive funny animated talking face")
        base = (
            f"3D Pixar Disney animated comedy movie scene, {char_desc}, {expr}, "
            f"set in {loc_desc}, vibrant cinematic warm colors, close-up vertical 9:16"
        )
        if include_dialogue:
            sfx_cue = SFX_FLOW_CUES.get(beat["sfx"], "natural subtle comedy sound effect")
            if beat["speaker"] == "Narrator":
                voice_line = f'An energetic Indian comedy narrator speaks in Hindi: "{beat["hindi"]}".'
            else:
                voice_line = (
                    f'{beat["speaker"]} looks expressively while talking with natural mouth lip-sync and hand gestures, '
                    f'speaking clearly in emotional conversational Hindi: "{beat["hindi"]}".'
                )
            prompts[idx] = f"{base}. {voice_line} Audio: {sfx_cue}, clear spoken voice, no background music."
        else:
            prompts[idx] = f"{base}, expressive lip movement and hand gestures"
    return prompts


def find_episode_flow_clip(
    episode: EpisodeSpec, beat_idx: int, flow_clips_dir: Optional[Path]
) -> Optional[Path]:
    """Look up an episode-specific Google Flow AI (.mp4) scene clip."""
    if not flow_clips_dir or not flow_clips_dir.exists():
        return None
    clip_subdir = episode.get("clip_subdir") if isinstance(episode, dict) else None
    base_dir = (flow_clips_dir / str(clip_subdir)) if clip_subdir else flow_clips_dir
    ep_dir = base_dir / f"ep{episode['ep']:03d}"
    for path in (
        ep_dir / f"scene_{beat_idx:02d}.mp4",
        ep_dir / f"scene_{beat_idx}.mp4",
        ep_dir / f"{beat_idx:02d}.mp4",
    ):
        if path.exists() and path.stat().st_size > 10_000:
            return path
    return None


def find_flow_clip_for_beat(
    episode: EpisodeSpec, beat_idx: int, speaker: str, flow_clips_dir: Optional[Path]
) -> Optional[Path]:
    """Look up an uploaded Google Flow AI (.mp4) video clip by episode scene, character, or location."""
    ep_clip = find_episode_flow_clip(episode, beat_idx, flow_clips_dir)
    if ep_clip is not None:
        return ep_clip
    if not flow_clips_dir or not flow_clips_dir.exists():
        return None
    for path in (
        flow_clips_dir / "chars" / f"{speaker.lower()}.mp4",
        flow_clips_dir / "locations" / f"{episode['location']}.mp4",
    ):
        if path.exists() and path.stat().st_size > 10_000:
            return path
    return None


def _compute_audio_energy_envelope(voiceover_wav: Optional[Path], total_frames: int) -> np.ndarray:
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


def _fit_vertical_9_16(img_bgr: np.ndarray) -> np.ndarray:
    h, w = img_bgr.shape[:2]
    if w == WIDTH and h == HEIGHT:
        return img_bgr
    scale = max(WIDTH / float(w), HEIGHT / float(h))
    nw, nh = int(round(w * scale)), int(round(h * scale))
    resized = cv2.resize(img_bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
    x0 = max(0, (nw - WIDTH) // 2)
    y0 = max(0, (nh - HEIGHT) // 2)
    return resized[y0 : y0 + HEIGHT, x0 : x0 + WIDTH]


def _draw_anime_speed_lines(frame: np.ndarray, t: float, color: Tuple[int, int, int]) -> None:
    cx, cy = WIDTH // 2, int(HEIGHT * 0.48)
    for k in range(28):
        ang = (k * (2 * math.pi / 28.0)) + math.sin(t * 16) * 0.04
        r_in = int(430 + 60 * ((k + int(t * 24)) % 3))
        r_out = 1180
        x1, y1 = int(cx + r_in * math.cos(ang)), int(cy + r_in * math.sin(ang))
        x2, y2 = int(cx + r_out * math.cos(ang)), int(cy + r_out * math.sin(ang))
        cv2.line(frame, (x1, y1), (x2, y2), color, 3 if k % 2 == 0 else 2, cv2.LINE_AA)


def _draw_fallback_rich_backdrop(episode: EpisodeSpec, speaker: str, t: float) -> np.ndarray:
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
    episode: EpisodeSpec,
    missing_indices: List[int],
    work_dir: Path,
    settings: Optional[Settings],
    db: Optional[Database],
) -> Dict[int, Path]:
    if settings is None or db is None or not missing_indices:
        return {}
    images: Dict[int, Path] = {}
    custom_prompts = episode.get("keyframe_prompts") if isinstance(episode, dict) else None
    all_prompts = dict(custom_prompts) if custom_prompts else {i: p["keyframe_prompt"] for i, p in build_anime_flow_prompts(episode).items()}
    prompts = {i: all_prompts[i] for i in missing_indices if i in all_prompts}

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
    native_flow_audio: bool = False,
) -> Path:
    """Render 1080x1920 episode using Flow AI MP4 clips where uploaded, else AI Horde 3D Pixar + 2.5D motion."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    flow_dir = settings.flow_clips_dir if settings else None
    flow_speed = max(0.85, min(1.35, float(getattr(settings, "flow_speed_multiplier", 1.10)))) if settings else 1.10

    # 1. Check for real Flow AI .mp4 clips first
    flow_clips: Dict[int, cv2.VideoCapture] = {}
    flow_fps: Dict[int, float] = {}
    flow_src_pos: Dict[int, int] = {}
    missing_indices: List[int] = []
    for bt in timings:
        clip_path = find_flow_clip_for_beat(episode, bt.index, bt.speaker, flow_dir)
        if clip_path is not None:
            cap = cv2.VideoCapture(str(clip_path))
            if cap.isOpened():
                flow_clips[bt.index] = cap
                src_fps = float(cap.get(cv2.CAP_PROP_FPS) or FPS)
                flow_fps[bt.index] = src_fps if 10.0 <= src_fps <= 120.0 else float(FPS)
                flow_src_pos[bt.index] = -1
                continue
        missing_indices.append(bt.index)

    if flow_clips and db is not None:
        s_label = str(episode.get("series_label", "")) if isinstance(episode, dict) else ""
        ep_tag = f"{s_label} Ep {episode['ep']}" if s_label else f"Ep {episode['ep']}"
        db.log_event("INFO", "sharma_visuals", f"Using {len(flow_clips)} Flow AI video clip(s) for {ep_tag}")

    # 2. Fetch AI Horde 3D Pixar frames for any scenes without a Flow AI clip
    ai_paths = _fetch_episode_ai_images(episode, missing_indices, out_mp4.parent, settings, db)
    upscaled_frames: Dict[int, np.ndarray] = {}
    for idx, p in sorted(ai_paths.items()):
        img = cv2.imread(str(p))
        if img is not None:
            upscaled_frames[idx] = _sharpen_and_upscale(img)

    fallback_img = next(iter(upscaled_frames.values()), None)
    total_frames = max(int(round(total_duration_sec * FPS)), FPS)
    energy_env = _compute_audio_energy_envelope(voiceover_wav, total_frames)
    if native_flow_audio and timings:
        freeze_start_sec = timings[-1].end_sec
    else:
        freeze_start_sec = max(total_duration_sec - 4.0, timings[-1].start_sec + 1.0 if timings else total_duration_sec - 4.0)

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(out_mp4), fourcc, FPS, (WIDTH, HEIGHT))
    if not writer.isOpened():
        raise RuntimeError(f"OpenCV VideoWriter failed to open {out_mp4}")

    try:
        last_flow_frame: Dict[int, np.ndarray] = {}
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

            if active_beat.index in flow_clips:
                if is_freeze and active_beat.index in last_flow_frame:
                    frame = last_flow_frame[active_beat.index].copy()
                else:
                    cap = flow_clips[active_beat.index]
                    src_fps = flow_fps.get(active_beat.index, float(FPS))
                    trim_offset = active_beat.start_trim_sec if native_flow_audio else 0.0
                    desired_src_idx = max(0, int((trim_offset + (cur_sec - active_beat.start_sec) * flow_speed) * src_fps))
                    cur_pos = flow_src_pos.get(active_beat.index, -1)
                    raw_f = last_flow_frame.get(active_beat.index)
                    while cur_pos < desired_src_idx:
                        ok, fetched = cap.read()
                        if not ok or fetched is None:
                            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                            ok, fetched = cap.read()
                            if not ok or fetched is None:
                                break
                        raw_f = _fit_vertical_9_16(fetched)
                        cur_pos += 1
                    flow_src_pos[active_beat.index] = cur_pos
                    frame = raw_f.copy() if raw_f is not None else _draw_fallback_rich_backdrop(episode, active_beat.speaker, cur_sec)
                    last_flow_frame[active_beat.index] = frame.copy()
            else:
                src_img = upscaled_frames.get(active_beat.index, fallback_img)
                if src_img is None:
                    frame = _draw_fallback_rich_backdrop(episode, active_beat.speaker, cur_sec)
                else:
                    if is_freeze:
                        zoom = 1.14
                        crop_w, crop_h = int(WIDTH / zoom), int(HEIGHT / zoom)
                        dx, dy = (WIDTH - crop_w) // 2, (HEIGHT - crop_h) // 2
                    else:
                        if active_beat.reaction == "shock" or active_beat.sfx in ("vine_boom", "glass_shatter"):
                            zoom = 1.02 + 0.18 * (1.0 - (1.0 - bt_progress) ** 3)
                        elif active_beat.index % 2 == 0:
                            zoom = 1.14 - 0.10 * bt_progress
                        else:
                            zoom = 1.03 + 0.11 * bt_progress

                        crop_w, crop_h = int(WIDTH / zoom), int(HEIGHT / zoom)
                        pan_dir = 1 if active_beat.index % 2 == 1 else -1
                        dx = int((WIDTH - crop_w) / 2 + pan_dir * (bt_progress - 0.5) * 32)
                        dy = int((HEIGHT - crop_h) / 2 + math.sin(bt_progress * math.pi) * 14)

                        if active_beat.reaction in ("shock", "steam") and bt_progress < 0.35:
                            dx += int(math.sin(f_idx * 2.7) * 14)
                            dy += int(math.cos(f_idx * 3.1) * 14)

                        dx = max(0, min(WIDTH - crop_w, dx))
                        dy = max(0, min(HEIGHT - crop_h, dy))
                    frame = cv2.resize(src_img[dy : dy + crop_h, dx : dx + crop_w], (WIDTH, HEIGHT), interpolation=cv2.INTER_LINEAR)

            sp_style = CHARACTER_STYLES.get(active_beat.speaker, CHARACTER_STYLES["Narrator"])
            custom_color = episode.get("badge_color") if isinstance(episode, dict) else None
            sp_color = custom_color if custom_color else sp_style["color"]  # type: ignore[assignment]
            custom_role = episode.get("role_label") if isinstance(episode, dict) else None
            sp_name = str(custom_role) if custom_role else str(sp_style["role"])
            custom_badge = episode.get("badge_label") if isinstance(episode, dict) else None
            badge_text = str(custom_badge) if custom_badge else f"EP {episode['ep']:02d} | {sp_name}"
            full_header = str(custom_badge) if custom_badge else f"SHARMA NIWAS  |  EP {episode['ep']:02d}  |  ARC {episode['arc']}"
            ep_num = int(episode.get("ep", 0))
            default_cta = f"NEXT: EP {ep_num + 1} -> SUBSCRIBE" if 1 <= ep_num < 100 else "NEXT EPISODE -> SUBSCRIBE"
            cta_text = str(episode.get("cta_label")) if isinstance(episode, dict) and episode.get("cta_label") else default_cta

            if native_flow_audio:
                # Minimal unobtrusive episode badge so Flow AI character faces & acting stay clean
                badge_w = min(WIDTH - 72, max(430, 48 + len(badge_text) * 16))
                cv2.rectangle(frame, (36, 36), (badge_w, 86), (18, 20, 30), -1)
                cv2.rectangle(frame, (36, 36), (badge_w, 86), sp_color, 2)
                cv2.putText(frame, badge_text, (52, 70), cv2.FONT_HERSHEY_DUPLEX, 0.72, sp_color, 2, cv2.LINE_AA)
            else:
                if not is_freeze and (active_beat.reaction in ("shock", "steam") or active_beat.sfx in ("vine_boom", "whistle_blow", "glass_shatter")):
                    _draw_anime_speed_lines(frame, cur_sec, (65, 215, 255) if active_beat.reaction == "shock" else (70, 70, 245))

                overlay = frame.copy()
                cv2.rectangle(overlay, (0, 0), (WIDTH, 215), (10, 12, 20), -1)
                cv2.addWeighted(overlay, 0.55, frame, 0.45, 0, frame)

                cv2.rectangle(frame, (45, 52), (WIDTH - 45, 118), (22, 24, 34), -1)
                cv2.rectangle(frame, (45, 52), (WIDTH - 45, 118), sp_color if custom_color else (55, 195, 245), 3)
                cv2.putText(frame, full_header, (85, 97), cv2.FONT_HERSHEY_DUPLEX, 0.92, sp_color if custom_color else (55, 195, 245), 2, cv2.LINE_AA)

                cv2.rectangle(frame, (45, 136), (520, 194), (20, 22, 32), -1)
                cv2.rectangle(frame, (45, 136), (520, 194), sp_color, 3)
                cv2.putText(frame, sp_name, (72, 176), cv2.FONT_HERSHEY_DUPLEX, 0.85, sp_color, 2, cv2.LINE_AA)

                amp = float(energy_env[f_idx]) if not is_freeze else 0.1
                for b_i in range(10):
                    bx = 560 + b_i * 46
                    bh = int(10 + 38 * amp * (0.55 + 0.45 * abs(math.sin(cur_sec * 16 + b_i * 0.8))))
                    cv2.rectangle(frame, (bx, 188 - bh), (bx + 26, 188), sp_color, -1)

            if is_freeze:
                # Keep ending vibrant (no harsh grayscale drop that causes early swipe-aways)
                accent = custom_color if custom_color else (55, 195, 245)
                tint = frame.copy()
                cv2.rectangle(tint, (0, 0), (WIDTH, HEIGHT), (12, 16, 28), -1)
                cv2.addWeighted(tint, 0.25, frame, 0.75, 0, frame)
                cv2.rectangle(frame, (18, 18), (WIDTH - 18, HEIGHT - 18), accent, 10)
                cv2.rectangle(frame, (60, 230), (WIDTH - 60, 335), (18, 20, 30), -1)
                cv2.rectangle(frame, (60, 230), (WIDTH - 60, 335), accent, 4)
                (tw, _th), _ = cv2.getTextSize(cta_text, cv2.FONT_HERSHEY_DUPLEX, 0.98, 3)
                tx = max(80, (WIDTH - tw) // 2)
                cv2.putText(frame, cta_text, (tx, 298), cv2.FONT_HERSHEY_DUPLEX, 0.98, accent, 3, cv2.LINE_AA)

            writer.write(frame)
    finally:
        for cap in flow_clips.values():
            cap.release()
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

    accent = episode.get("badge_color") if isinstance(episode, dict) and episode.get("badge_color") else (55, 195, 245)
    thumb_header = str(episode.get("thumb_header")) if isinstance(episode, dict) and episode.get("thumb_header") else f"SHARMA NIWAS  EP {episode['ep']:02d}"
    cv2.rectangle(canvas, (30, 30), (WIDTH - 30, HEIGHT - 30), accent, 8)
    cv2.rectangle(canvas, (65, 80), (WIDTH - 65, 190), (16, 18, 28), -1)
    cv2.rectangle(canvas, (65, 80), (WIDTH - 65, 190), accent, 4)
    (htw, _hth), _ = cv2.getTextSize(thumb_header, cv2.FONT_HERSHEY_DUPLEX, 1.25, 3)
    htx = max(85, (WIDTH - htw) // 2)
    cv2.putText(canvas, thumb_header, (htx, 152), cv2.FONT_HERSHEY_DUPLEX, 1.25, accent, 3, cv2.LINE_AA)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_png), canvas)
    return out_png
