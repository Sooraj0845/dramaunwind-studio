"""Build a multi-plane 2.5D anime parallax HyperFrames project (HTML/CSS/SVG/GSAP).

Recreates the smooth multi-layer parallax + moving sprite look using:
- Existing dark anime keyframes from assets/backgrounds/ as rich painted depth planes
- Independently animated SVG/CSS sprites (falling hammer, gliding winged warriors,
  spinning World Heart + multiverse threads, rotating Doctor Strange mandala,
  exploding ice shards, drifting clouds/birds/embers/snow/rain)
- Exact Whisper auto-captions popped cleanly in Devanagari
- ZERO "Director's Cut" text anywhere in the output video.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent.parent
BG_SRC = ROOT / "assets" / "backgrounds"
HF_DIR = ROOT / "hyperframes"
HF_ASSETS_BG = HF_DIR / "assets" / "bg"

# 14 Secret Wars Ep 2 scenes synced cleanly to uploaded ElevenLabs VO (202.79s)
EP02_SCENES: List[Dict[str, Any]] = [
    {
        "id": "sc01", "start": 0.0, "end": 11.5, "bg": "sw_ep01_08_hammer.jpg",
        "title": "SECRET WARS", "sub": "EPISODE 2 • आख़िरी बगावत",
        "accent": "#60EFFF", "fx": "hammer_corps", "cam": "tilt_up",
        "tint": "linear-gradient(180deg, rgba(8,14,38,0.48), rgba(16,28,58,0.18), rgba(5,10,20,0.68))",
    },
    {
        "id": "sc02", "start": 11.5, "end": 29.0, "bg": "sw_ep01_06_arena.jpg",
        "title": "THOR CORPS", "sub": "बर्फीली जंग",
        "accent": "#7DD3FC", "fx": "snow_birds", "cam": "pan_right",
        "tint": "linear-gradient(180deg, rgba(10,22,48,0.52), rgba(20,56,92,0.20), rgba(6,12,24,0.72))",
    },
    {
        "id": "sc03", "start": 29.0, "end": 38.0, "bg": "sw_ep01_06_arena.jpg",
        "title": "", "sub": "",
        "accent": "#7DD3FC", "fx": "rings_cyan", "cam": "zoom_in_tight",
        "tint": "linear-gradient(180deg, rgba(8,20,42,0.55), rgba(14,48,74,0.22), rgba(4,10,20,0.76))",
    },
    {
        "id": "sc04", "start": 38.0, "end": 53.5, "bg": "sw_ep01_04_reed_kneel.jpg",
        "title": "WANDA", "sub": "बर्फ़ में कैद ताकत",
        "accent": "#FF5A68", "fx": "vault_sparks", "cam": "tilt_down",
        "tint": "linear-gradient(180deg, rgba(12,18,36,0.55), rgba(75,14,28,0.24), rgba(10,6,14,0.78))",
    },
    {
        "id": "sc05", "start": 53.5, "end": 72.0, "bg": "sw_ep01_03_patchwork.jpg",
        "title": "BOOM!", "sub": "आख़िर वो जाग गई!",
        "accent": "#FF5A5A", "fx": "ice_shatter", "cam": "zoom_burst",
        "tint": "linear-gradient(180deg, rgba(64,8,16,0.48), rgba(185,28,28,0.22), rgba(18,4,8,0.72))",
    },
    {
        "id": "sc06", "start": 72.0, "end": 77.5, "bg": "sw_ep01_01_sky.jpg",
        "title": "", "sub": "",
        "accent": "#FF5A5A", "fx": "sunburst_red", "cam": "zoom_in_tight",
        "tint": "linear-gradient(180deg, rgba(45,6,12,0.58), rgba(150,24,24,0.28), rgba(10,4,6,0.78))",
    },
    {
        "id": "sc07", "start": 77.5, "end": 105.0, "bg": "sw_ep01_03_patchwork.jpg",
        "title": "WORLD HEART", "sub": "डूम की कमज़ोरी",
        "accent": "#34D399", "fx": "world_heart", "cam": "tilt_up",
        "tint": "linear-gradient(180deg, rgba(4,24,22,0.55), rgba(6,78,59,0.22), rgba(2,12,12,0.78))",
    },
    {
        "id": "sc08", "start": 105.0, "end": 110.5, "bg": "sw_ep01_02_doom_throne.jpg",
        "title": "", "sub": "",
        "accent": "#34D399", "fx": "doom_glow", "cam": "zoom_in_tight",
        "tint": "linear-gradient(180deg, rgba(2,14,10,0.48), rgba(6,78,59,0.16), rgba(2,8,8,0.78))",
    },
    {
        "id": "sc09", "start": 110.5, "end": 137.0, "bg": "sw_ep01_07_bunker.jpg",
        "title": "DOCTOR STRANGE", "sub": "खामोश साया",
        "accent": "#F5C445", "fx": "mandala", "cam": "pan_left",
        "tint": "linear-gradient(180deg, rgba(10,12,32,0.56), rgba(120,53,15,0.20), rgba(8,6,18,0.78))",
    },
    {
        "id": "sc10", "start": 137.0, "end": 146.5, "bg": "sw_ep01_05_doom_balcony.jpg",
        "title": "", "sub": "",
        "accent": "#FBBF24", "fx": "gold_ash", "cam": "tilt_up",
        "tint": "linear-gradient(180deg, rgba(24,12,8,0.48), rgba(180,83,9,0.22), rgba(10,6,12,0.74))",
    },
    {
        "id": "sc11", "start": 146.5, "end": 162.0, "bg": "sw_ep01_08_hammer.jpg",
        "title": "FINAL CLASH", "sub": "बगावत की आग",
        "accent": "#F5C445", "fx": "clash_beams", "cam": "zoom_burst",
        "tint": "linear-gradient(180deg, rgba(28,8,44,0.46), rgba(127,29,29,0.24), rgba(8,4,14,0.76))",
    },
    {
        "id": "sc12", "start": 162.0, "end": 169.5, "bg": "sw_ep01_02_doom_throne.jpg",
        "title": "NO!", "sub": "ये दुनिया मेरी है!",
        "accent": "#FF4D4D", "fx": "sunburst_red", "cam": "shake_tight",
        "tint": "linear-gradient(180deg, rgba(38,4,10,0.52), rgba(6,78,59,0.18), rgba(12,2,6,0.82))",
    },
    {
        "id": "sc13", "start": 169.5, "end": 194.5, "bg": "sw_ep01_05_doom_balcony.jpg",
        "title": "SNAP!", "sub": "आख़िरी धागा टूटा",
        "accent": "#34D399", "fx": "mask_smile", "cam": "tilt_down",
        "tint": "linear-gradient(180deg, rgba(6,10,24,0.62), rgba(16,24,42,0.42), rgba(4,8,16,0.88))",
    },
    {
        "id": "sc14", "start": 194.5, "end": 202.79, "bg": "sw_ep01_02_doom_throne.jpg",
        "title": "EPISODE 3", "sub": "कमेंट में लिखो: DOOM",
        "accent": "#34D399", "fx": "rings_gold", "cam": "zoom_out",
        "tint": "linear-gradient(180deg, rgba(2,10,22,0.56), rgba(6,78,59,0.26), rgba(2,6,14,0.82))",
    },
]


def probe_duration(audio_path: Path) -> float:
    for tool in ("ffprobe", "ffmpeg"):
        if shutil.which(tool):
            if tool == "ffprobe":
                r = subprocess.run(
                    [tool, "-v", "error", "-show_entries", "format=duration",
                     "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)],
                    capture_output=True, text=True,
                )
                if r.returncode == 0 and r.stdout.strip():
                    return float(r.stdout.strip())
            else:
                r = subprocess.run([tool, "-i", str(audio_path)], capture_output=True, text=True)
                m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", r.stderr)
                if m:
                    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return 202.79


def svg_sprite_markup(sid: str, fx: str, accent: str) -> str:
    """Crisp layered SVG motion sprites animated deterministically by GSAP."""
    if fx == "hammer_corps":
        return f"""
        <svg class="fx-svg" viewBox="0 0 1080 1920" preserveAspectRatio="xMidYMid slice">
          <g class="ring-spin-{sid}" opacity="0.55">
            <circle cx="540" cy="760" r="220" fill="none" stroke="{accent}" stroke-width="3"/>
            <circle cx="540" cy="760" r="360" fill="none" stroke="#F5C445" stroke-width="2" stroke-dasharray="28 16"/>
            <circle cx="540" cy="760" r="490" fill="none" stroke="{accent}" stroke-width="2" opacity="0.6"/>
          </g>
          <g class="birds-{sid}" fill="#0B0F1A" opacity="0.7">
            <path d="M120 420 Q145 395 170 420 Q145 410 120 420Z"/>
            <path d="M220 360 Q242 338 264 360 Q242 350 220 360Z"/>
            <path d="M840 390 Q864 366 888 390 Q864 378 840 390Z"/>
            <path d="M740 320 Q762 298 784 320 Q762 308 740 320Z"/>
          </g>
          <g class="glide-{sid}">
            <polygon points="-240,620 -150,590 -180,660" fill="#991B1B" opacity="0.9"/>
            <rect x="-190" y="575" width="44" height="58" rx="8" fill="#1E293B" stroke="{accent}" stroke-width="3"/>
            <polygon points="0,585 95,555 62,628" fill="#991B1B" opacity="0.9"/>
            <rect x="48" y="542" width="46" height="60" rx="8" fill="#1E293B" stroke="{accent}" stroke-width="3"/>
            <polygon points="220,635 310,605 280,672" fill="#991B1B" opacity="0.9"/>
            <rect x="268" y="592" width="42" height="56" rx="8" fill="#1E293B" stroke="{accent}" stroke-width="3"/>
          </g>
          <g class="bolt-{sid}" stroke="#E0F2FE" stroke-width="7" fill="none" stroke-linecap="round">
            <polyline points="540,0 495,210 565,420 510,650 570,920"/>
            <polyline points="690,0 640,180 710,360 660,590" stroke="{accent}" stroke-width="4"/>
          </g>
        </svg>"""
    if fx == "world_heart":
        threads = "".join(
            f'<line class="thread-{sid}" x1="540" y1="900" x2="{100 + i * 125}" y2="0" stroke="#F5C445" stroke-width="4" opacity="0.82"/>'
            for i in range(8)
        )
        return f"""
        <svg class="fx-svg" viewBox="0 0 1080 1920" preserveAspectRatio="xMidYMid slice">
          {threads}
          <g class="ring-spin-{sid}" transform-origin="540 900">
            <ellipse cx="540" cy="900" rx="280" ry="96" fill="none" stroke="#94A3B8" stroke-width="9"/>
            <ellipse cx="540" cy="900" rx="96" ry="280" fill="none" stroke="#64748B" stroke-width="8"/>
            <ellipse cx="540" cy="900" rx="340" ry="138" fill="none" stroke="#34D399" stroke-width="4" opacity="0.75"/>
          </g>
          <circle class="pulse-{sid}" cx="540" cy="900" r="108" fill="#34D399" opacity="0.34"/>
          <circle class="pulse-{sid}" cx="540" cy="900" r="66" fill="#059669" stroke="#A7F3D0" stroke-width="5"/>
          <circle cx="540" cy="900" r="26" fill="#FFFFFF"/>
        </svg>"""
    if fx == "mandala":
        ticks = "".join(
            f'<line x1="540" y1="530" x2="540" y2="575" stroke="#F5C445" stroke-width="4" transform="rotate({k * 22.5} 540 860)"/>'
            for k in range(16)
        )
        return f"""
        <svg class="fx-svg" viewBox="0 0 1080 1920" preserveAspectRatio="xMidYMid slice">
          <g class="ring-spin-{sid}" transform-origin="540 860" opacity="0.88">
            <circle cx="540" cy="860" r="330" fill="none" stroke="#F5C445" stroke-width="7"/>
            <circle cx="540" cy="860" r="260" fill="none" stroke="#FDE047" stroke-width="4"/>
            <polygon points="540,600 800,860 540,1120 280,860" fill="none" stroke="#F5C445" stroke-width="5"/>
            <polygon points="356,676 724,676 724,1044 356,1044" fill="none" stroke="#FDE047" stroke-width="5"/>
            {ticks}
          </g>
        </svg>"""
    if fx == "ice_shatter":
        shards = "".join(
            f'<polygon class="shard-{sid}" points="{540 + (i % 5 - 2) * 140},{880 + (i % 3 - 1) * 120} {578 + (i % 5 - 2) * 140},{930 + (i % 3 - 1) * 120} {508 + (i % 5 - 2) * 140},{940 + (i % 3 - 1) * 120}" fill="#BAE6FD" opacity="0.85"/>'
            for i in range(12)
        )
        return f"""
        <svg class="fx-svg" viewBox="0 0 1080 1920" preserveAspectRatio="xMidYMid slice">
          <g class="ring-spin-{sid}" transform-origin="540 900" opacity="0.45">
            {''.join(f'<polygon points="540,900 {540 + int(1100 * __import__("math").cos(k * 0.42))},{900 + int(1100 * __import__("math").sin(k * 0.42))} {540 + int(1100 * __import__("math").cos(k * 0.42 + 0.19))},{900 + int(1100 * __import__("math").sin(k * 0.42 + 0.19))}" fill="#FF6B6B"/>' for k in range(15))}
          </g>
          {shards}
          <circle class="pulse-{sid}" cx="540" cy="900" r="190" fill="none" stroke="#EF4444" stroke-width="8"/>
        </svg>"""
    if fx == "clash_beams":
        return f"""
        <svg class="fx-svg" viewBox="0 0 1080 1920" preserveAspectRatio="xMidYMid slice">
          <line class="bolt-{sid}" x1="0" y1="1450" x2="540" y2="860" stroke="#38BDF8" stroke-width="14" stroke-linecap="round"/>
          <line class="bolt-{sid}" x1="1080" y1="1450" x2="540" y2="860" stroke="#FF4444" stroke-width="14" stroke-linecap="round"/>
          <circle class="pulse-{sid}" cx="540" cy="860" r="130" fill="#FDE047" opacity="0.42"/>
          <circle class="pulse-{sid}" cx="540" cy="860" r="56" fill="#FFFFFF" opacity="0.92"/>
        </svg>"""
    if fx == "mask_smile":
        return f"""
        <svg class="fx-svg" viewBox="0 0 1080 1920" preserveAspectRatio="xMidYMid slice">
          <g class="smile-{sid}" opacity="0">
            <ellipse cx="435" cy="760" rx="52" ry="18" transform="rotate(11 435 760)" fill="#34D399"/>
            <ellipse cx="645" cy="760" rx="52" ry="18" transform="rotate(-11 645 760)" fill="#34D399"/>
            <path d="M 410 855 Q 540 945 670 855" fill="none" stroke="#34D399" stroke-width="12" stroke-linecap="round"/>
          </g>
          <g class="mask-drop-{sid}">
            <polygon points="468,1160 612,1160 622,1268 584,1352 540,1372 496,1352 458,1268" fill="#B8C4CC" stroke="#1E293B" stroke-width="5"/>
            <polygon points="484,1222 526,1232 522,1248 488,1240" fill="#064E3B"/>
            <polygon points="596,1222 554,1232 558,1248 592,1240" fill="#064E3B"/>
            <line x1="504" y1="1296" x2="504" y2="1334" stroke="#1E293B" stroke-width="6"/>
            <line x1="522" y1="1296" x2="522" y2="1338" stroke="#1E293B" stroke-width="6"/>
            <line x1="540" y1="1296" x2="540" y2="1340" stroke="#1E293B" stroke-width="6"/>
            <line x1="558" y1="1296" x2="558" y2="1338" stroke="#1E293B" stroke-width="6"/>
            <line x1="576" y1="1296" x2="576" y2="1334" stroke="#1E293B" stroke-width="6"/>
          </g>
        </svg>"""
    # Default ambient concentric rings + floating birds/ash silhouettes
    return f"""
    <svg class="fx-svg" viewBox="0 0 1080 1920" preserveAspectRatio="xMidYMid slice">
      <g class="ring-spin-{sid}" transform-origin="540 860" opacity="0.48">
        <circle cx="540" cy="860" r="240" fill="none" stroke="{accent}" stroke-width="4"/>
        <circle cx="540" cy="860" r="380" fill="none" stroke="{accent}" stroke-width="2" stroke-dasharray="24 18"/>
      </g>
      <g class="birds-{sid}" fill="{accent}" opacity="0.65">
        <circle cx="190" cy="460" r="6"/><circle cx="880" cy="520" r="8"/>
        <circle cx="320" cy="1340" r="5"/><circle cx="780" cy="1280" r="7"/>
        <circle cx="520" cy="390" r="5"/><circle cx="660" cy="1420" r="6"/>
      </g>
    </svg>"""


def build_html(audio_path: Path, captions_path: Path, aspect: str, fps: int) -> Path:
    width, height = (1080, 1920) if aspect == "9:16" else (1920, 1080)
    total_dur = round(probe_duration(audio_path), 2)
    cap_data = json.loads(captions_path.read_text(encoding="utf-8")) if captions_path.exists() else {"phrases": []}
    phrases = cap_data.get("phrases", [])

    # Ensure every referenced anime keyframe is copied cleanly inside hyperframes/assets/bg/
    HF_ASSETS_BG.mkdir(parents=True, exist_ok=True)
    for sc in EP02_SCENES:
        src = BG_SRC / sc["bg"]
        if src.exists():
            shutil.copy2(src, HF_ASSETS_BG / sc["bg"])

    # Build deterministic scene HTML clips + GSAP timeline steps
    scene_html_parts: List[str] = []
    gsap_lines: List[str] = []
    for idx, sc in enumerate(EP02_SCENES):
        s0 = float(sc["start"])
        s1 = total_dur if idx == len(EP02_SCENES) - 1 else min(float(sc["end"]), total_dur)
        dur = max(0.5, round(s1 - s0, 3))
        sid = sc["id"]
        accent = sc["accent"]

        title_block = ""
        if sc["title"]:
            title_block = f"""
            <div id="{sid}-title-wrap" class="title-wrap">
              <div class="title-main" style="color:{accent}">{html.escape(sc['title'])}</div>
              <div class="title-sub">{html.escape(sc['sub'])}</div>
            </div>"""

        scene_html_parts.append(f"""
        <div id="{sid}" class="clip scene" data-start="{s0:.3f}" data-duration="{dur:.3f}" data-track-index="1" style="z-index:{10 + idx};">
          <div id="{sid}-bg" class="plane-bg" style="background-image:url('assets/bg/{sc['bg']}');"></div>
          <div class="plane-tint" style="background:{sc['tint']};"></div>
          <div class="plane-ridge" id="{sid}-ridge"></div>
          <div id="{sid}-fx" class="plane-fx" data-layout-allow-overflow="true">
            {svg_sprite_markup(sid, sc['fx'], accent)}
          </div>
          <div id="{sid}-fg" class="plane-fg"></div>
          {title_block}
        </div>""")

        # Multi-plane 2.5D parallax camera presets (zero CSS transform conflicts!)
        cam = sc["cam"]
        if cam == "tilt_up":
            bg_from, bg_to = "{ scale: 1.18, y: 45 }", "{ scale: 1.12, y: -55 }"
            fg_from, fg_to = "{ y: 90 }", "{ y: -120 }"
        elif cam == "tilt_down":
            bg_from, bg_to = "{ scale: 1.14, y: -48 }", "{ scale: 1.18, y: 52 }"
            fg_from, fg_to = "{ y: -80 }", "{ y: 120 }"
        elif cam == "pan_right":
            bg_from, bg_to = "{ scale: 1.22, x: -55 }", "{ scale: 1.22, x: 55 }"
            fg_from, fg_to = "{ x: -110 }", "{ x: 110 }"
        elif cam == "pan_left":
            bg_from, bg_to = "{ scale: 1.22, x: 55 }", "{ scale: 1.22, x: -55 }"
            fg_from, fg_to = "{ x: 110 }", "{ x: -110 }"
        elif cam == "zoom_burst":
            bg_from, bg_to = "{ scale: 1.04 }", "{ scale: 1.24 }"
            fg_from, fg_to = "{ scale: 1.0, y: 40 }", "{ scale: 1.18, y: -60 }"
        elif cam == "shake_tight":
            bg_from, bg_to = "{ scale: 1.32, x: -14 }", "{ scale: 1.36, x: 14 }"
            fg_from, fg_to = "{ y: 20 }", "{ y: -35 }"
        elif cam == "zoom_out":
            bg_from, bg_to = "{ scale: 1.26 }", "{ scale: 1.06 }"
            fg_from, fg_to = "{ y: -30 }", "{ y: 55 }"
        else:  # zoom_in_tight
            bg_from, bg_to = "{ scale: 1.18 }", "{ scale: 1.34 }"
            fg_from, fg_to = "{ y: 25 }", "{ y: -45 }"

        gsap_lines.append(
            f'tl.fromTo("#{sid}-bg", {bg_from}, {{ ...{bg_to}, duration: {dur:.3f}, ease: "sine.inOut" }}, {s0:.3f});'
        )
        gsap_lines.append(
            f'tl.fromTo("#{sid}-fg", {fg_from}, {{ ...{fg_to}, duration: {dur:.3f}, ease: "none" }}, {s0:.3f});'
        )
        gsap_lines.append(
            f'tl.fromTo("#{sid}-ridge", {{ x: -24 }}, {{ x: 24, duration: {dur:.3f}, ease: "none" }}, {s0:.3f});'
        )
        if sc["title"]:
            t_in = min(dur - 0.5, 4.6)
            gsap_lines.append(
                f'tl.fromTo("#{sid}-title-wrap", {{ opacity: 0, y: -32, scale: 0.92 }}, {{ opacity: 1, y: 0, scale: 1, duration: 0.42, ease: "back.out(1.6)" }}, {s0 + 0.15:.3f});'
            )
            gsap_lines.append(
                f'tl.to("#{sid}-title-wrap", {{ opacity: 0, y: -18, duration: 0.35, ease: "power2.in" }}, {s0 + t_in:.3f});'
            )

        # Scene-specific SVG motion sprite choreography
        fx = sc["fx"]
        if fx in ("hammer_corps", "world_heart", "mandala", "ice_shatter", "rings_cyan", "rings_gold", "doom_glow", "vault_sparks", "gold_ash", "sunburst_red"):
            gsap_lines.append(
                f'tl.fromTo(".ring-spin-{sid}", {{ rotation: 0 }}, {{ rotation: {180 if dur > 10 else 95}, duration: {dur:.3f}, ease: "none", transformOrigin: "50% 50%" }}, {s0:.3f});'
            )
        if fx == "hammer_corps":
            gsap_lines.append(
                f'tl.fromTo(".glide-{sid}", {{ x: 1380, y: 0 }}, {{ x: -420, y: 40, duration: {dur:.3f}, ease: "none" }}, {s0:.3f});'
            )
            gsap_lines.append(
                f'tl.fromTo(".bolt-{sid}", {{ opacity: 0.95 }}, {{ opacity: 0.0, duration: 0.45, repeat: 3, yoyo: true }}, {s0 + 0.1:.3f});'
            )
        if fx in ("world_heart", "ice_shatter", "clash_beams"):
            gsap_lines.append(
                f'tl.fromTo(".pulse-{sid}", {{ scale: 0.92, transformOrigin: "50% 50%" }}, {{ scale: 1.16, duration: 0.75, repeat: {max(1, int(dur / 1.5))}, yoyo: true, ease: "sine.inOut" }}, {s0:.3f});'
            )
        if fx == "ice_shatter":
            gsap_lines.append(
                f'tl.fromTo(".shard-{sid}", {{ scale: 0.25, opacity: 1, transformOrigin: "540px 900px" }}, {{ scale: 1.9, opacity: 0.12, duration: {min(dur, 4.5):.3f}, ease: "power3.out" }}, {s0 + 0.1:.3f});'
            )
        if fx == "mask_smile":
            gsap_lines.append(
                f'tl.fromTo(".mask-drop-{sid}", {{ y: -420, rotation: -18, transformOrigin: "540px 1240px" }}, {{ y: 0, rotation: 8, duration: 2.0, ease: "bounce.out" }}, {s0 + 2.0:.3f});'
            )
            gsap_lines.append(
                f'tl.fromTo(".smile-{sid}", {{ opacity: 0, scale: 0.85, transformOrigin: "540px 820px" }}, {{ opacity: 0.92, scale: 1.0, duration: 2.4, ease: "power2.out" }}, {s0 + 9.0:.3f});'
            )
        gsap_lines.append(
            f'tl.fromTo(".birds-{sid}", {{ x: -40, y: 20 }}, {{ x: 45, y: -55, duration: {dur:.3f}, ease: "none" }}, {s0:.3f});'
        )

    # Whisper auto-captions layer (exact phrase timestamps!)
    cap_html_parts: List[str] = []
    for ci, ph in enumerate(phrases):
        c0 = max(0.0, float(ph["start"]))
        c1 = min(total_dur, float(ph["end"]))
        cdur = max(0.35, round(c1 - c0, 3))
        if c0 >= total_dur:
            break
        txt = html.escape(str(ph["text"]).strip())
        cap_html_parts.append(
            f'<div id="cap-{ci}" class="clip cap-box" data-start="{c0:.3f}" data-duration="{cdur:.3f}" data-track-index="2">'
            f'<span id="cap-t-{ci}" class="cap-text">{txt}</span></div>'
        )
        gsap_lines.append(
            f'tl.fromTo("#cap-t-{ci}", {{ opacity: 0, y: 14, scale: 0.96 }}, {{ opacity: 1, y: 0, scale: 1, duration: 0.14, ease: "power2.out" }}, {c0:.3f});'
        )

    # Notice: ZERO "Director's Cut" text anywhere!
    html_doc = f"""<!doctype html>
<html lang="hi">
<head>
  <meta charset="utf-8" />
  <title>Secret Wars Ep 2 — HyperFrames</title>
  <style>
    @font-face {{
      font-family: "NotoDeva";
      src: url("assets/fonts/NotoSansDevanagari-Bold.ttf") format("truetype");
      font-weight: 700;
      font-style: normal;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html, body {{ width: {width}px; height: {height}px; overflow: hidden; background: #040812; font-family: "NotoDeva", sans-serif; }}
    #root {{ position: relative; width: {width}px; height: {height}px; overflow: hidden; background: #040812; }}
    .scene {{ position: absolute; inset: 0; overflow: hidden; }}
    .plane-bg {{
      position: absolute; inset: -10%;
      background-size: cover; background-position: center;
      will-change: transform;
    }}
    .plane-tint {{ position: absolute; inset: 0; pointer-events: none; }}
    .plane-ridge {{
      position: absolute; left: -6%; right: -6%; bottom: 0; height: 22%;
      background: linear-gradient(180deg, rgba(4,8,18,0) 0%, rgba(4,8,18,0.88) 72%, rgba(4,8,18,0.98) 100%);
      pointer-events: none;
    }}
    .plane-fx {{ position: absolute; inset: 0; pointer-events: none; }}
    .fx-svg {{ width: 100%; height: 100%; }}
    .plane-fg {{
      position: absolute; left: -5%; right: -5%; bottom: -8%; height: 34%;
      background: radial-gradient(ellipse at 50% 100%, rgba(52,211,153,0.16), transparent 68%);
      pointer-events: none;
    }}
    .brand {{
      position: absolute; top: 44px; right: 48px; z-index: 90;
      font-size: 22px; font-weight: 700; letter-spacing: 2px;
      color: rgba(226,232,240,0.68); text-shadow: 0 2px 10px rgba(0,0,0,0.85);
    }}
    .title-wrap {{
      position: absolute; top: {'190px' if aspect == '9:16' else '92px'}; left: 60px; right: 60px;
      text-align: center; z-index: 60; pointer-events: none;
    }}
    .title-main {{
      font-size: {'86px' if aspect == '9:16' else '78px'}; font-weight: 700; line-height: 1.05;
      text-shadow: 0 6px 0 #050912, 0 0 28px rgba(0,0,0,0.9);
    }}
    .title-sub {{
      margin-top: 14px; font-size: {'40px' if aspect == '9:16' else '36px'}; font-weight: 700;
      color: #FFFFFF; text-shadow: 0 4px 0 #050912, 0 0 18px rgba(0,0,0,0.95);
    }}
    .cap-box {{
      position: absolute; left: 64px; right: 64px;
      bottom: {'195px' if aspect == '9:16' else '78px'};
      z-index: 80; text-align: center; pointer-events: none;
    }}
    .cap-text {{
      display: inline-block; padding: 12px 26px; border-radius: 14px;
      background: rgba(4,8,18,0.72); border: 1px solid rgba(255,255,255,0.14);
      color: #FFFFFF; font-size: {'42px' if aspect == '9:16' else '38px'};
      font-weight: 700; line-height: 1.32;
      text-shadow: 0 3px 10px rgba(0,0,0,0.95);
    }}
  </style>
  <script src="assets/vendor/gsap.min.js"></script>
</head>
<body>
  <div id="root" data-composition-id="main" data-start="0" data-duration="{total_dur:.2f}" data-width="{width}" data-height="{height}" data-fps="{fps}">
    <div id="brand-badge" class="clip brand" data-start="0" data-duration="{total_dur:.2f}" data-track-index="3">DRAMAUNWIND STUDIO • SECRET WARS</div>
    {''.join(scene_html_parts)}
    {''.join(cap_html_parts)}
  </div>
  <script>
    const tl = gsap.timeline({{ paused: true }});
    {chr(10).join('    ' + ln for ln in gsap_lines)}
    window.__timelines = window.__timelines || {{}};
    window.__timelines["main"] = tl;
  </script>
</body>
</html>
"""
    out_html = HF_DIR / "index.html"
    out_html.write_text(html_doc, encoding="utf-8")
    print(f"Built HyperFrames composition: {out_html} ({width}x{height} @ {fps}fps, {total_dur:.2f}s, {len(EP02_SCENES)} scenes, {len(phrases)} Whisper captions)", flush=True)
    return out_html


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate HyperFrames HTML/GSAP anime parallax composition.")
    parser.add_argument("--audio", required=True)
    parser.add_argument("--captions", required=True)
    parser.add_argument("--aspect-ratio", choices=["9:16", "16:9"], default="9:16")
    parser.add_argument("--fps", type=int, default=30)
    args = parser.parse_args()
    build_html(Path(args.audio), Path(args.captions), args.aspect_ratio, args.fps)
    return 0


if __name__ == "__main__":
    sys.exit(main())
