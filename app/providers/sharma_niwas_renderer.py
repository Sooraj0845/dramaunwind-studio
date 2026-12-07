"""Flat-Vector 2D Sitcom Animator for Sharma Niwas (1080x1920 vertical 9:16)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from app.data import EpisodeSpec


WIDTH = 1080
HEIGHT = 1920
FPS = 30


# Character visual specs in BGR matching Pages 2–4 of the Sharma Niwas Bible
CHARACTER_STYLES: Dict[str, Dict[str, object]] = {
    "Ramesh": {"color": (130, 130, 130), "shirt": (240, 240, 240), "skin": (150, 185, 225), "glasses": True, "moustache": "thick", "role": "RAMESH (PAPA)"},
    "Sunita": {"color": (50, 210, 250), "shirt": (45, 200, 245), "skin": (155, 190, 230), "bindi": True, "dabba": True, "role": "SUNITA (MAMA)"},
    "Pintu": {"color": (20, 135, 250), "shirt": (25, 135, 250), "skin": (155, 190, 230), "earphone": True, "hoodie": True, "role": "PINTU"},
    "Ria": {"color": (150, 185, 20), "shirt": (150, 185, 20), "skin": (160, 195, 235), "head_glasses": True, "phone": True, "role": "RIA"},
    "Golu": {"color": (240, 155, 50), "shirt": (240, 155, 50), "skin": (165, 200, 238), "kid": True, "role": "GOLU"},
    "Dadi": {"color": (245, 245, 245), "shirt": (240, 240, 245), "skin": (150, 180, 218), "red_border": True, "glasses": True, "chai": True, "role": "DADI (KAMLA)"},
    "Tripathi": {"color": (190, 240, 255), "shirt": (190, 235, 250), "skin": (145, 180, 220), "jacket": True, "moustache": "tiny", "whistle": True, "role": "SEC. TRIPATHI"},
    "Pinky": {"color": (150, 100, 240), "shirt": (150, 100, 240), "skin": (165, 200, 238), "head_glasses": True, "bindi": True, "role": "PINKY AUNTY"},
    "Tanya": {"color": (250, 155, 180), "shirt": (245, 245, 245), "skin": (165, 200, 238), "glasses": True, "bob": True, "role": "TANYA"},
    "Iyer": {"color": (85, 190, 65), "shirt": (245, 245, 245), "skin": (135, 170, 210), "lanyard": True, "coffee": True, "role": "MR. IYER"},
    "Raju": {"color": (80, 80, 245), "shirt": (75, 75, 240), "skin": (145, 180, 220), "helmet": True, "role": "RAJU BHAIYA"},
    "Moti": {"color": (70, 155, 215), "shirt": (40, 50, 220), "skin": (70, 155, 215), "dog": True, "role": "MOTI"},
    "Seth": {"color": (250, 250, 250), "shirt": (248, 248, 248), "skin": (145, 180, 220), "gold_chain": True, "sunglasses": True, "role": "SETH DHANRAJ"},
    "Narrator": {"color": (55, 195, 245), "shirt": (70, 80, 120), "skin": (155, 190, 230), "role": "SHARMA NIWAS"},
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


def _draw_bg(location: str) -> np.ndarray:
    """Draw warm mustard/teal/maroon/cream flat-vector 2D sitcom backdrop."""
    # Warm sky or wall gradient
    canvas = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
    if location in ("gate", "terrace", "compound", "cricket", "train"):
        top = np.array([235, 205, 155], dtype=np.float32)  # Warm sky blue-cream
        bot = np.array([150, 210, 245], dtype=np.float32)  # Warm horizon gold
    elif location in ("courtroom", "office"):
        top = np.array([155, 190, 220], dtype=np.float32)
        bot = np.array([95, 130, 165], dtype=np.float32)
    else:
        top = np.array([175, 225, 245], dtype=np.float32)  # Warm cream indoor wall
        bot = np.array([125, 175, 205], dtype=np.float32)

    y_ratio = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None, None]
    canvas[:] = (top * (1.0 - y_ratio) + bot * y_ratio).astype(np.uint8)

    # Ground / floor band
    floor_color = (70, 115, 145) if location in ("living_room", "tripathi_flat", "pinky_flat", "iyer_flat", "courtroom") else (105, 145, 115)
    cv2.rectangle(canvas, (0, HEIGHT - 540), (WIDTH, HEIGHT), floor_color, -1)
    cv2.line(canvas, (0, HEIGHT - 540), (WIDTH, HEIGHT - 540), (30, 30, 35), 5)

    # Signature 3-floor Sharma Niwas building + green water tank + clotheslines on exterior scenes
    if location in ("gate", "compound", "terrace"):
        # 50-year-old cracked cream building
        cv2.rectangle(canvas, (150, 380), (WIDTH - 150, HEIGHT - 540), (195, 228, 245), -1)
        cv2.rectangle(canvas, (150, 380), (WIDTH - 150, HEIGHT - 540), (30, 30, 35), 5)
        # Green water tank on top!
        cv2.rectangle(canvas, (390, 245), (690, 380), (75, 155, 70), -1)
        cv2.rectangle(canvas, (390, 245), (690, 380), (25, 35, 25), 5)
        # Balcony windows across 3 floors
        for fy in (460, 740, 1020):
            for wx in (240, 480, 720):
                cv2.rectangle(canvas, (wx, fy), (wx + 120, fy + 160), (130, 130, 50), -1)
                cv2.rectangle(canvas, (wx, fy), (wx + 120, fy + 160), (30, 30, 35), 4)
        # Crack on cream wall
        cv2.polylines(canvas, [np.array([[220, 420], [250, 520], [235, 630], [260, 720]])], False, (85, 95, 110), 4)
        # Clothesline
        cv2.line(canvas, (150, 690), (WIDTH - 150, 710), (40, 40, 45), 3)
        cv2.rectangle(canvas, (300, 695), (370, 790), (50, 210, 245), -1)
        cv2.rectangle(canvas, (640, 702), (710, 795), (150, 100, 240), -1)
    elif location == "cricket":
        cv2.rectangle(canvas, (0, HEIGHT - 540), (WIDTH, HEIGHT), (65, 165, 75), -1)
        for sx in (510, 540, 570):
            cv2.line(canvas, (sx, HEIGHT - 660), (sx, HEIGHT - 520), (40, 180, 230), 6)
    elif location == "courtroom":
        cv2.rectangle(canvas, (220, 450), (WIDTH - 220, 780), (55, 80, 135), -1)
        cv2.rectangle(canvas, (220, 450), (WIDTH - 220, 780), (30, 30, 35), 5)
        cv2.rectangle(canvas, (140, 920), (WIDTH - 140, 1180), (55, 85, 145), -1)
        cv2.rectangle(canvas, (140, 920), (WIDTH - 140, 1180), (30, 30, 35), 5)
    else:
        # Cozy interior window & wall frame
        cv2.rectangle(canvas, (110, 310), (410, 620), (235, 220, 175), -1)
        cv2.rectangle(canvas, (110, 310), (410, 620), (35, 35, 40), 5)
        cv2.line(canvas, (260, 310), (260, 620), (35, 35, 40), 4)
        cv2.line(canvas, (110, 465), (410, 465), (35, 35, 40), 4)
        # Wall painting / clock
        cv2.circle(canvas, (810, 430), 85, (245, 245, 245), -1, cv2.LINE_AA)
        cv2.circle(canvas, (810, 430), 85, (35, 35, 40), 5, cv2.LINE_AA)
        cv2.line(canvas, (810, 430), (810, 375), (35, 35, 40), 4)
        cv2.line(canvas, (810, 430), (855, 445), (40, 40, 200), 4)

    return canvas


def _draw_moti(frame: np.ndarray, cx: int, cy: int, scale: float, t: float, speaking: bool) -> None:
    """Draw Moti the golden-brown street dog with floppy ear and red collar."""
    s = scale
    bob = int(math.sin(t * math.pi * 6) * 10 * s) if speaking else 0
    y = cy + bob
    # Body
    cv2.ellipse(frame, (cx, int(y + 70 * s)), (int(115 * s), int(70 * s)), 0, 0, 360, (70, 155, 215), -1, cv2.LINE_AA)
    cv2.ellipse(frame, (cx, int(y + 70 * s)), (int(115 * s), int(70 * s)), 0, 0, 360, (25, 25, 30), 4, cv2.LINE_AA)
    # Wagging tail
    wag = int(math.sin(t * math.pi * 12) * 28 * s)
    cv2.line(frame, (int(cx + 100 * s), int(y + 50 * s)), (int(cx + 150 * s), int(y + 10 * s + wag)), (70, 155, 215), max(4, int(14 * s)), cv2.LINE_AA)
    # Red collar
    cv2.rectangle(frame, (int(cx - 80 * s), int(y + 15 * s)), (int(cx - 10 * s), int(y + 38 * s)), (40, 40, 225), -1)
    # Head + floppy ear
    hx, hy = int(cx - 55 * s), int(y - 25 * s)
    cv2.circle(frame, (hx, hy), int(62 * s), (70, 155, 215), -1, cv2.LINE_AA)
    cv2.circle(frame, (hx, hy), int(62 * s), (25, 25, 30), 4, cv2.LINE_AA)
    cv2.ellipse(frame, (int(hx + 45 * s), int(hy + 12 * s)), (int(22 * s), int(48 * s)), -15, 0, 360, (45, 110, 165), -1, cv2.LINE_AA)
    cv2.ellipse(frame, (int(hx + 45 * s), int(hy + 12 * s)), (int(22 * s), int(48 * s)), -15, 0, 360, (25, 25, 30), 3, cv2.LINE_AA)
    # Eyes + nose + smirk/bark
    cv2.circle(frame, (int(hx - 20 * s), int(hy - 12 * s)), int(12 * s), (255, 255, 255), -1, cv2.LINE_AA)
    cv2.circle(frame, (int(hx - 20 * s), int(hy - 12 * s)), int(6 * s), (20, 20, 25), -1, cv2.LINE_AA)
    cv2.circle(frame, (int(hx - 48 * s), int(hy + 10 * s)), int(10 * s), (25, 25, 30), -1, cv2.LINE_AA)
    if speaking:
        cv2.ellipse(frame, (int(hx - 25 * s), int(hy + 32 * s)), (int(18 * s), int(14 * s)), 0, 0, 360, (60, 50, 190), -1, cv2.LINE_AA)


def _draw_character(
    frame: np.ndarray,
    speaker: str,
    cx: int,
    cy: int,
    scale: float,
    t: float,
    speaking: bool,
    reaction: str,
) -> None:
    """Draw a flat-vector 2D Sharma Niwas character with signature clothes, props, and reactions."""
    style = CHARACTER_STYLES.get(speaker, CHARACTER_STYLES["Narrator"])
    if style.get("dog"):
        _draw_moti(frame, cx, cy + int(90 * scale), scale, t, speaking)
        return

    s = scale * (0.82 if style.get("kid") else 1.0)
    bob = int(math.sin(t * math.pi * 6) * 7 * s) if speaking else int(math.sin(t * math.pi * 2) * 3 * s)
    if reaction == "shock":
        bob += int(math.sin(t * 45) * 6)

    hy = cy + bob
    shirt_bgr = style["shirt"]  # type: ignore[assignment]
    skin_bgr = style["skin"]    # type: ignore[assignment]
    accent_bgr = style["color"] # type: ignore[assignment]

    # Torso + thick flat-vector outline
    torso_w = int((135 if speaker == "Tripathi" else 112) * s)
    cv2.ellipse(frame, (cx, int(hy + 185 * s)), (torso_w, int(145 * s)), 0, 180, 360, shirt_bgr, -1, cv2.LINE_AA)
    cv2.ellipse(frame, (cx, int(hy + 185 * s)), (torso_w, int(145 * s)), 0, 180, 360, (25, 25, 30), 4, cv2.LINE_AA)

    if style.get("jacket"):
        cv2.rectangle(frame, (cx - int(75 * s), int(hy + 65 * s)), (cx + int(75 * s), int(hy + 185 * s)), (35, 35, 42), -1)
    if style.get("red_border"):
        cv2.line(frame, (cx - int(65 * s), int(hy + 80 * s)), (cx + int(40 * s), int(hy + 180 * s)), (45, 45, 215), max(4, int(10 * s)))
    if style.get("lanyard"):
        cv2.line(frame, (cx - int(30 * s), int(hy + 65 * s)), (cx, int(hy + 145 * s)), (85, 190, 65), 6)
        cv2.line(frame, (cx + int(30 * s), int(hy + 65 * s)), (cx, int(hy + 145 * s)), (85, 190, 65), 6)
    if style.get("gold_chain"):
        cv2.ellipse(frame, (cx, int(hy + 90 * s)), (int(42 * s), int(28 * s)), 0, 0, 180, (40, 200, 250), max(4, int(8 * s)))
    if style.get("whistle"):
        cv2.circle(frame, (cx, int(hy + 118 * s)), int(14 * s), (200, 210, 220), -1, cv2.LINE_AA)

    # Head
    cv2.circle(frame, (cx, hy), int(86 * s), skin_bgr, -1, cv2.LINE_AA)
    cv2.circle(frame, (cx, hy), int(86 * s), (25, 25, 30), 4, cv2.LINE_AA)

    # Hair styles
    hair_color = (225, 225, 230) if speaker == "Dadi" else (30, 28, 32)
    if style.get("bob"):
        cv2.ellipse(frame, (cx, int(hy - 20 * s)), (int(92 * s), int(65 * s)), 0, 170, 370, hair_color, -1, cv2.LINE_AA)
    elif speaker == "Golu":
        cv2.ellipse(frame, (cx, int(hy - 55 * s)), (int(48 * s), int(25 * s)), 0, 180, 360, hair_color, -1, cv2.LINE_AA)
        cv2.circle(frame, (cx, int(hy - 95 * s)), int(18 * s), hair_color, -1, cv2.LINE_AA)
    elif speaker in ("Sunita", "Pinky", "Dadi"):
        cv2.ellipse(frame, (cx, int(hy - 36 * s)), (int(84 * s), int(52 * s)), 0, 180, 360, hair_color, -1, cv2.LINE_AA)
        cv2.circle(frame, (cx + int(68 * s), int(hy - 55 * s)), int(24 * s), hair_color, -1, cv2.LINE_AA)
    else:
        cv2.ellipse(frame, (cx, int(hy - 38 * s)), (int(84 * s), int(52 * s)), 0, 180, 360, hair_color, -1, cv2.LINE_AA)

    if style.get("helmet"):
        cv2.ellipse(frame, (cx, int(hy - 25 * s)), (int(94 * s), int(70 * s)), 0, 180, 360, (55, 55, 235), -1, cv2.LINE_AA)
        cv2.ellipse(frame, (cx, int(hy - 25 * s)), (int(94 * s), int(70 * s)), 0, 180, 360, (25, 25, 30), 4, cv2.LINE_AA)

    # Big expressive eyes (wider on shock!)
    blink = (int(t * 30) % 52) < 3 and reaction != "shock"
    eye_r = int((18 if reaction == "shock" else 14) * s)
    for ex in (cx - int(30 * s), cx + int(30 * s)):
        ey = int(hy - 12 * s)
        if blink:
            cv2.line(frame, (ex - int(12 * s), ey), (ex + int(12 * s), ey), (25, 25, 30), 4, cv2.LINE_AA)
        else:
            cv2.circle(frame, (ex, ey), eye_r, (255, 255, 255), -1, cv2.LINE_AA)
            cv2.circle(frame, (ex, ey), eye_r, (25, 25, 30), 3, cv2.LINE_AA)
            cv2.circle(frame, (ex + (3 if speaking else 0), ey), int(7 * s), (20, 20, 25), -1, cv2.LINE_AA)
        if style.get("glasses"):
            cv2.circle(frame, (ex, ey), int(23 * s), (35, 35, 45), 3, cv2.LINE_AA)
        if style.get("sunglasses"):
            cv2.rectangle(frame, (ex - int(25 * s), ey - int(14 * s)), (ex + int(25 * s), ey + int(14 * s)), (20, 20, 25), -1)
    if style.get("glasses") or style.get("sunglasses"):
        cv2.line(frame, (cx - int(8 * s), int(hy - 12 * s)), (cx + int(8 * s), int(hy - 12 * s)), (30, 30, 35), 4)
    if style.get("head_glasses"):
        for gx in (cx - int(24 * s), cx + int(24 * s)):
            cv2.circle(frame, (gx, int(hy - 65 * s)), int(16 * s), (30, 30, 35), 4, cv2.LINE_AA)

    if style.get("bindi"):
        cv2.circle(frame, (cx, int(hy - 32 * s)), int(8 * s), (40, 40, 225), -1, cv2.LINE_AA)

    # Moustache
    if style.get("moustache") == "thick":
        cv2.ellipse(frame, (cx, int(hy + 22 * s)), (int(32 * s), int(11 * s)), 0, 180, 360, (25, 25, 30), -1, cv2.LINE_AA)
    elif style.get("moustache") == "tiny":
        cv2.rectangle(frame, (cx - int(14 * s), int(hy + 16 * s)), (cx + int(14 * s), int(hy + 24 * s)), (25, 25, 30), -1)

    # Mouth (jaw drop vs lip-sync vs smile)
    if reaction == "shock":
        cv2.ellipse(frame, (cx, int(hy + 44 * s)), (int(22 * s), int(26 * s)), 0, 0, 360, (45, 35, 145), -1, cv2.LINE_AA)
    elif speaking:
        open_h = int((7 + 13 * abs(math.sin(t * math.pi * 11))) * s)
        cv2.ellipse(frame, (cx, int(hy + 38 * s)), (int(20 * s), open_h), 0, 0, 360, (45, 35, 145), -1, cv2.LINE_AA)
    else:
        cv2.ellipse(frame, (cx, int(hy + 34 * s)), (int(18 * s), int(9 * s)), 0, 0, 180, (35, 35, 45), 3, cv2.LINE_AA)

    # Signature props
    if style.get("dabba"):
        cv2.rectangle(frame, (cx + int(85 * s), int(hy + 90 * s)), (cx + int(155 * s), int(hy + 175 * s)), (210, 215, 225), -1)
        cv2.rectangle(frame, (cx + int(85 * s), int(hy + 90 * s)), (cx + int(155 * s), int(hy + 175 * s)), (30, 30, 35), 3)
    if style.get("chai") or style.get("coffee"):
        cv2.rectangle(frame, (cx - int(145 * s), int(hy + 100 * s)), (cx - int(95 * s), int(hy + 165 * s)), (220, 225, 230), -1)
        cv2.rectangle(frame, (cx - int(145 * s), int(hy + 100 * s)), (cx - int(95 * s), int(hy + 165 * s)), (30, 30, 35), 3)
    if style.get("phone"):
        cv2.rectangle(frame, (cx + int(95 * s), int(hy + 30 * s)), (cx + int(140 * s), int(hy + 115 * s)), (35, 35, 45), -1)
        cv2.rectangle(frame, (cx + int(102 * s), int(hy + 38 * s)), (cx + int(133 * s), int(hy + 102 * s)), accent_bgr, -1)

    # Exaggerated 2D cartoon reactions (steam from ears, sweat drop, !?!)
    if reaction == "steam":
        for side in (-1, 1):
            puff_x = cx + side * int((115 + 22 * math.sin(t * 18)) * s)
            puff_y = int(hy - 20 * s - abs(math.sin(t * 12)) * 25 * s)
            cv2.circle(frame, (puff_x, puff_y), int(22 * s), (250, 250, 255), -1, cv2.LINE_AA)
            cv2.circle(frame, (puff_x, puff_y), int(22 * s), (40, 40, 45), 2, cv2.LINE_AA)
    elif reaction == "sweat":
        sy = int(hy - 45 * s + ((t * 90) % 30) * s)
        cv2.circle(frame, (cx + int(82 * s), sy), int(12 * s), (255, 195, 80), -1, cv2.LINE_AA)
    elif reaction == "shock":
        cv2.putText(frame, "!?!", (cx + int(95 * s), int(hy - 65 * s)), cv2.FONT_HERSHEY_DUPLEX, 1.5 * s, (45, 45, 235), 4, cv2.LINE_AA)


def render_episode_visuals(
    episode: EpisodeSpec,
    timings: List[BeatTiming],
    total_duration_sec: float,
    out_mp4: Path,
) -> Path:
    """Render complete synchronized 1080x1920 2D flat-vector sitcom episode video."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    bg_base = _draw_bg(episode["location"])
    total_frames = max(int(round(total_duration_sec * FPS)), FPS)

    # Freeze-frame on last 4.0 seconds (punchline + "Next: ..." banner + Moti/Dadi cameo)
    freeze_start_sec = max(total_duration_sec - 4.0, timings[-1].start_sec + 1.0 if timings else total_duration_sec - 4.0)

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(out_mp4), fourcc, FPS, (WIDTH, HEIGHT))
    if not writer.isOpened():
        raise RuntimeError(f"OpenCV VideoWriter failed to open {out_mp4}")

    try:
        # Collect main recurring co-star for visual chemistry
        cast_order = [b.speaker for b in timings if b.speaker != "Narrator"]
        co_star_default = cast_order[1] if len(cast_order) > 1 else "Dadi"

        for f_idx in range(total_frames):
            cur_sec = f_idx / float(FPS)
            is_freeze = cur_sec >= freeze_start_sec

            active_beat = timings[-1]
            for bt in timings:
                if bt.start_sec <= cur_sec <= bt.end_sec:
                    active_beat = bt
                    break

            speaker = active_beat.speaker
            other = next((s for s in cast_order if s != speaker), co_star_default)

            frame = bg_base.copy()
            anim_t = freeze_start_sec if is_freeze else cur_sec

            # Draw listening co-star on left, active speaker centered/right
            if speaker != "Narrator":
                if other and other != speaker:
                    _draw_character(frame, other, int(WIDTH * 0.25), int(HEIGHT * 0.57), 1.05, anim_t, False, "normal")
                _draw_character(
                    frame,
                    speaker,
                    int(WIDTH * 0.64),
                    int(HEIGHT * 0.54),
                    1.38,
                    anim_t,
                    speaking=not is_freeze,
                    reaction=active_beat.reaction,
                )
            else:
                _draw_character(frame, co_star_default, int(WIDTH * 0.34), int(HEIGHT * 0.56), 1.15, anim_t, False, "normal")
                _draw_character(frame, "Dadi", int(WIDTH * 0.68), int(HEIGHT * 0.56), 1.15, anim_t, False, active_beat.reaction)

            # Top Episode Badge
            cv2.rectangle(frame, (45, 58), (WIDTH - 45, 128), (22, 24, 34), -1)
            cv2.rectangle(frame, (45, 58), (WIDTH - 45, 128), (55, 195, 245), 3)
            ep_label = f"SHARMA NIWAS  |  EP {episode['ep']:02d}  |  ARC {episode['arc']}"
            cv2.putText(frame, ep_label, (85, 105), cv2.FONT_HERSHEY_DUPLEX, 0.92, (55, 195, 245), 2, cv2.LINE_AA)

            # Speaker colour tag above caption area
            sp_style = CHARACTER_STYLES.get(speaker, CHARACTER_STYLES["Narrator"])
            sp_color = sp_style["color"]  # type: ignore[assignment]
            sp_name = str(sp_style["role"])
            cv2.rectangle(frame, (70, 146), (520, 202), (22, 24, 34), -1)
            cv2.rectangle(frame, (70, 146), (520, 202), sp_color, 3)
            cv2.putText(frame, sp_name, (94, 185), cv2.FONT_HERSHEY_DUPLEX, 0.85, sp_color, 2, cv2.LINE_AA)

            # Freeze-frame comic punchline & Dadi/Moti loop cameo!
            if is_freeze:
                # Slight comic border flash + Moti/Dadi cameo corner badge
                cv2.rectangle(frame, (20, 20), (WIDTH - 20, HEIGHT - 20), (55, 195, 245), 8)
                cameo_char = "Moti" if episode["sign_off"] == "moti" else "Dadi"
                _draw_character(frame, cameo_char, int(WIDTH * 0.84), int(HEIGHT * 0.77), 0.68, cur_sec, True, "smug")
                cv2.rectangle(frame, (60, 235), (WIDTH - 60, 325), (30, 32, 46), -1)
                cv2.rectangle(frame, (60, 235), (WIDTH - 60, 325), (55, 195, 245), 3)
                cv2.putText(frame, "NEXT EPISODE COMING UP ->", (175, 293), cv2.FONT_HERSHEY_DUPLEX, 1.05, (55, 195, 245), 2, cv2.LINE_AA)

            writer.write(frame)
    finally:
        writer.release()

    return out_mp4


def render_episode_thumbnail(episode: EpisodeSpec, out_png: Path) -> Path:
    """Create crisp 1080x1920 vertical episode thumbnail."""
    canvas = _draw_bg(episode["location"])
    lead = next((b["speaker"] for b in episode["beats"] if b["speaker"] != "Narrator"), "Ramesh")
    _draw_character(canvas, lead, WIDTH // 2, int(HEIGHT * 0.53), 1.65, 0.2, True, "shock")
    cv2.rectangle(canvas, (35, 35), (WIDTH - 35, HEIGHT - 35), (55, 195, 245), 8)
    cv2.rectangle(canvas, (70, 90), (WIDTH - 70, 200), (20, 22, 32), -1)
    cv2.rectangle(canvas, (70, 90), (WIDTH - 70, 200), (55, 195, 245), 4)
    cv2.putText(canvas, f"SHARMA NIWAS  EP {episode['ep']:02d}", (145, 162), cv2.FONT_HERSHEY_DUPLEX, 1.35, (55, 195, 245), 3, cv2.LINE_AA)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_png), canvas)
    return out_png
