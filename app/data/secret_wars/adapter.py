"""Adapter mapping SecretWarsEpisodeSpec into the shared Shorts rendering/audio/subtitle pipeline."""

from __future__ import annotations

from typing import Any, Dict

from app.data.secret_wars import SecretWarsEpisodeSpec
from app.data.secret_wars.prompts import build_secret_wars_flow_prompts


def to_episode_adapter(sw_ep: SecretWarsEpisodeSpec) -> Dict[str, Any]:
    """Adapt a Secret Wars episode for synthesize_episode_dialogue / render_episode_visuals / subtitles."""
    is_pred = sw_ep["series"] == "secret_wars_predictions"
    clip_subdir = "sw_pred" if is_pred else "sw_saga"
    total = sw_ep["total_eps"]
    ep_num = sw_ep["ep"]

    if sw_ep["series"] == "secret_wars_predictions":
        role_label = "STORY"
    else:
        role_label = "COMIC SAGA"

    badge_color = (65, 220, 255) if is_pred else (95, 110, 255)  # BGR cyan-gold / comic crimson
    cta_label = (
        f"PART {ep_num + 1}/{total} -> SUBSCRIBE"
        if ep_num < total
        else "REWATCH PART 1 -> SUBSCRIBE"
    )
    flow_prompts = build_secret_wars_flow_prompts(sw_ep)
    keyframe_prompts = {idx: pair["keyframe_prompt"] for idx, pair in flow_prompts.items()}

    return {
        "ep": ep_num,
        "arc": sw_ep["part"],
        "arc_title": sw_ep["part_title"],
        "title": sw_ep["title"],
        "location": sw_ep["location"],
        "hook": sw_ep["hook"],
        "beats": [
            {
                "speaker": b["speaker"],
                "hindi": b["hindi"],
                "sfx": b["sfx"],
                "reaction": "shock" if b["emotion"] in ("shock", "intense", "cliffhanger") else "normal",
            }
            for b in sw_ep["beats"]
        ],
        "next_hook": sw_ep["next_hook"],
        "sign_off": "narrator",
        # Optional multi-series hooks read cleanly by renderer / subtitles / clip lookup
        "clip_subdir": clip_subdir,
        "series_label": "Secret Wars Predictions" if is_pred else "Secret Wars Saga",
        "badge_label": f"SECRET WARS {ep_num:02d}/{total}",
        "role_label": role_label,
        "badge_color": badge_color,
        "thumb_header": f"SECRET WARS  {ep_num:02d}/{total}",
        "cta_label": cta_label,
        "ass_style": "mystery",
        "style_profile": "mystery",
        "force_tts_voiceover": True,
        "tts_category": "mystery",
        "narrator_persona": "a deep, dramatic, gripping Indian cinematic anime storyteller",
        "keyframe_prompts": keyframe_prompts,
    }
