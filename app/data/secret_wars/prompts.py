"""Copyright-safe Google Flow AI 2D comic-anime prompt builder & exporter for Secret Wars Hindi series."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Dict, List

from app.data.secret_wars import (
    SecretWarsEpisodeSpec,
    get_prediction_episodes,
    get_saga_episodes,
)

SW_SFX_CUES: Dict[str, str] = {
    "whoosh": "sleek cinematic dimensional whoosh transition sound effect",
    "ba_dum_tss": "crisp punchy dramatic drum hit outro sound effect",
    "vine_boom": "deep cinematic sub-bass boom impact sound effect",
    "ding_idea": "bright sharp cinematic chime reveal sound effect",
    "sweat": "subtle tense low atmospheric rumble and rising pulse sound effect",
    "record_scratch": "sudden dramatic tape-stop freeze sting sound effect",
    "sad_trombone": "soft melancholic low brass fade sound effect",
    "dun_dun_dun": "epic dark orchestral suspense sting sound effect",
    "shock": "intense dramatic cinematic gasp and bass drop sting sound effect",
    "glass_shatter": "sharp cinematic crystalline glass shatter impact sound effect",
    "none": "subtle quiet cosmic ambient atmosphere",
}

EMOTION_CUES: Dict[str, str] = {
    "shock": "dramatic wide-eyed cinematic shock framing, sharp ink speed lines, pulsing rim light",
    "tense": "high-contrast brooding suspense framing, moody shadows, dramatic diagonal angle",
    "epic": "sweeping grand heroic low-angle comic-book composition, glowing atmospheric sparks",
    "dramatic": "intense theatrical graphic-novel chiaroscuro lighting, bold crisp ink linework",
    "curious": "intriguing mysterious framing, warm-cool split lighting, subtle glowing clues",
    "excited": "dynamic high-energy kinetic motion lines, vibrant comic color pop",
    "emotional": "poignant soft cinematic rim light, expressive heartfelt graphic-novel mood",
    "somber": "quiet melancholic muted twilight palette, soft falling ash or mist particles",
    "intense": "explosive kinetic action-panel composition, blazing energy arcs, fierce contrast",
    "happy": "bright celebratory warm golden highlights, uplifting vibrant palette",
    "cliffhanger": "sharp suspenseful zoom-in graphic-novel cliffhanger frame with glowing silhouette",
}

VOICE_TONE_CUES: Dict[str, str] = {
    "shock": "shocked breathless cinematic Hindi",
    "tense": "suspenseful gripping low-pitched Hindi",
    "epic": "powerful dramatic movie-trailer Hindi",
    "dramatic": "intense emotional storytelling Hindi",
    "curious": "mysterious intriguing cinematic storyteller Hindi",
    "excited": "thrilling high-energy action storyteller Hindi",
    "emotional": "heartfelt warm emotional Hindi",
    "somber": "calm reflective serious Hindi",
    "intense": "urgent high-energy action Hindi",
    "happy": "warm uplifting cinematic Hindi",
    "cliffhanger": "dramatic cliffhanger hook Hindi",
}


def build_secret_wars_flow_prompts(episode: SecretWarsEpisodeSpec) -> Dict[int, Dict[str, str]]:
    """Build 100% prominent-person-safe, SILENT visual-only 2D anime prompts for Google Flow.

    Hindi narration is spoken by the pipeline's single consistent TTS narrator (`force_tts_voiceover=True`)
    so Flow/Veo NEVER sees famous character names or triggers prominent-person safety blocks.
    """
    style_base = (
        "Original faceless stylized 2D graphic-novel anime illustration, bold crisp black ink linework, "
        "rich cinematic cel shading, non-photorealistic dark fantasy comic art, anonymous silhouettes only, "
        "9:16 vertical frame, no real people, no celebrity likenesses, no text, no logos, no watermarks"
    )
    prompts: Dict[int, Dict[str, str]] = {}
    for idx, beat in enumerate(episode["beats"], start=1):
        mood = EMOTION_CUES.get(beat["emotion"], EMOTION_CUES["dramatic"])
        keyframe_prompt = f"{style_base}, {beat['visual_cue']}, {mood}."
        video_prompt = (
            f"Silent stylized 2D graphic-novel anime motion shot: {beat['visual_cue']}, {mood}. "
            f"Smooth slow cinematic camera push-in, drifting glowing particles, dynamic pulsing rim lighting. "
            f"Strictly silent visual-only animation, NO speech, NO dialogue, NO voiceover, "
            f"anonymous fictional dark-fantasy ink art, no real people, no prominent persons, no text, no logos."
        )
        prompts[idx] = {
            "keyframe_prompt": keyframe_prompt,
            "video_prompt": video_prompt,
        }
    return prompts


def export_secret_wars_prompts_markdown(out_file: Path | None = None) -> str:
    pred_eps = get_prediction_episodes()
    saga_eps = get_saga_episodes()
    lines: List[str] = [
        "# Secret Wars Hindi Series — Copyright-Safe Google Flow AI Prompts",
        "",
        "Optimized for **Indian Hindi YouTube Shorts (`9:16`, `45–58s`)** with **100% original stylized 2D graphic-novel anime art**",
        "(zero copied comic panels, zero movie clips, zero brand logos, zero celebrity likenesses — safe for Flow moderation & YPP monetization).",
        "",
        "## Production Settings",
        "- **Folder Convention:**",
        "  - Series A (`15` Predictions): `assets/flow_clips/sw_pred/ep001/scene_01.mp4` ... `ep015/`",
        "  - Series B (`60` Comic Saga): `assets/flow_clips/sw_saga/ep001/scene_01.mp4` ... `ep060/`",
        "- **SILENT Visual-Only Flow Mode (`Return silent videos` ON!):** Generate pure visual 2D graphic-novel anime clips in Flow **with NO Hindi narration or character names pasted into Flow** (prevents Veo `prominent person` blocks & refunds!). Our pipeline automatically adds **one consistent deep Hindi storyteller voice (`Gemini TTS` / `edge-tts hi-IN-MadhurNeural`) + dark score + cinematic SFX + synced Hindi captions!**",
        "- **Low-Credit / Zero-Credit Tip:** For the 60-ep comic saga (`3,600` credits if full Veo), you can instead generate only the `Nano Banana` keyframes + pipeline Hindi voiceover + FFmpeg Ken Burns zoom/pan for **0 video credits**, saving Veo clips for Series A or hook/climax scenes!",
        "- **Overlay Card Tip:** Add `Part X/15` or `Part X/60` and the `रिपोर्ट्स पर आधारित` / `फैन प्रेडिक्शन` badge in editing/captions (keeps Flow images clean without garbled AI text).",
        "",
        "---",
        "",
        "# Series A: Secret Wars (2027) — Cinematic Hindi Story (15 Episodes)",
        "",
    ]

    for ep in pred_eps:
        prompts = build_secret_wars_flow_prompts(ep)
        lines.append(f"## {ep['title']} (`assets/flow_clips/sw_pred/ep{ep['ep']:03d}/`) — *{ep['part_title']}*")
        lines.append(f"- **Hook:** {ep['hook']}")
        lines.append(f"- **On-screen guide:** {ep['on_screen']}")
        lines.append(f"- **Pinned Comment CTA:** {ep['comment_cta']}")
        for idx, beat in enumerate(ep["beats"], start=1):
            pair = prompts[idx]
            lines.append(f"- **`scene_{idx:02d}.mp4`** (*{beat['emotion']}*, sfx: `{beat['sfx']}`):")
            lines.append(f"  - **Pipeline Hindi VO (auto-voiced by GitHub Actions — do NOT paste into Flow):** {beat['hindi']}")
            lines.append(f"  - **Keyframe (`Nano Banana 2.1`):** `{pair['keyframe_prompt']}`")
            lines.append(f"  - **Video (`Veo 3.1 - Lite`, `Return silent videos` ON):** `{pair['video_prompt']}`")
        lines.append("")

    lines.extend([
        "---",
        "",
        "# Series B: Marvel Secret Wars Complete Comic Saga (60 Episodes)",
        "",
    ])

    current_part = 0
    for ep in saga_eps:
        if ep["part"] != current_part:
            current_part = ep["part"]
            lines.append(f"### Part {current_part}: {ep['part_title']}")
            lines.append("")
        prompts = build_secret_wars_flow_prompts(ep)
        lines.append(f"## {ep['title']} (`assets/flow_clips/sw_saga/ep{ep['ep']:03d}/`)")
        lines.append(f"- **Hook:** {ep['hook']}")
        lines.append(f"- **On-screen guide:** {ep['on_screen']}")
        lines.append(f"- **Pinned Comment CTA:** {ep['comment_cta']}")
        for idx, beat in enumerate(ep["beats"], start=1):
            pair = prompts[idx]
            lines.append(f"- **`scene_{idx:02d}.mp4`** (*{beat['emotion']}*, sfx: `{beat['sfx']}`):")
            lines.append(f"  - **Pipeline Hindi VO (auto-voiced by GitHub Actions — do NOT paste into Flow):** {beat['hindi']}")
            lines.append(f"  - **Keyframe (`Nano Banana 2.1`):** `{pair['keyframe_prompt']}`")
            lines.append(f"  - **Video (`Veo 3.1 - Lite`, `Return silent videos` ON):** `{pair['video_prompt']}`")
        lines.append("")

    content = "\n".join(lines)
    if out_file is not None:
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(content, encoding="utf-8")
    return content


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Export Secret Wars Hindi Flow AI prompts markdown.")
    parser.add_argument("--out", default="docs/secret_wars_prompts.md")
    args = parser.parse_args()
    export_secret_wars_prompts_markdown(Path(args.out))
    print(f"Exported 75 Secret Wars episodes (15 predictions + 60 saga) to {args.out}")
