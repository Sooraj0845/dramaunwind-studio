"""YouTube Shorts metadata, YPP commentary disclosures, and pinned comment builder for Secret Wars."""

from __future__ import annotations

import unicodedata
from typing import List, Tuple

from app.data.secret_wars import SecretWarsEpisodeSpec


def _truncate_clean_text(text: str, max_len: int) -> str:
    clean = " ".join(text.split())
    if len(clean) <= max_len:
        return clean
    if max_len <= 1:
        return clean[:max_len]
    budget = max_len - 1
    cut = clean[:budget]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    while cut and (unicodedata.combining(cut[-1]) or cut[-1] == "\u094d"):
        cut = cut[:-1]
    cut = cut.rstrip(" ,;:-।?!")
    return f"{cut}…" if cut else clean[:budget]


def build_secret_wars_metadata(episode: SecretWarsEpisodeSpec) -> Tuple[str, str, List[str], str]:
    """Return (yt_title<=95, description, hashtags, pinned_comment_cta) optimized for Hindi Shorts."""
    part_tag = f"Part {episode['ep']}/{episode['total_eps']}"
    if episode["series"] == "secret_wars_predictions":
        suffix = f" | {part_tag} | Secret Wars #Shorts"
        series_name = "Avengers: Secret Wars (2027) — Hindi Predictions"
        if episode["label"] == "known_reports":
            disclosure = (
                "Note: Contains spoiler commentary based on publicly reported Doomsday ending summaries "
                "and critic reviews (not official movie footage). Original Hindi script & commentary by DramaUnwind Studio."
            )
        else:
            disclosure = (
                "Note: Fan prediction & analytical commentary based on reports and the 2015 comic arc — "
                "not a confirmed leak. Original Hindi script & commentary by DramaUnwind Studio."
            )
        hashtags = [
            "#Shorts",
            "#SecretWars",
            "#SecretWarsHindi",
            "#AvengersDoomsday",
            "#MarvelHindi",
            "#DoctorDoom",
            "#MCUHindi",
            "#DramaUnwindStudio",
        ]
    else:
        suffix = f" | {part_tag} | Secret Wars Saga #Shorts"
        series_name = "Marvel Secret Wars Complete Comic Saga (Hindi)"
        disclosure = (
            "Note: Original Hindi comic-history explanation & commentary using stylized original art "
            "(no copied comic panels or copyrighted footage). Created by DramaUnwind Studio."
        )
        hashtags = [
            "#Shorts",
            "#SecretWars",
            "#SecretWarsHindi",
            "#MarvelComicsHindi",
            "#DoctorDoom",
            "#MarvelHindi",
            "#ComicsExplained",
            "#DramaUnwindStudio",
        ]

    ep_label = episode["title"].split("–", 1)[-1].strip() if "–" in episode["title"] else episode["title"]
    hook_budget = max(14, 95 - len(suffix))
    candidate = f"{_truncate_clean_text(episode['hook'], hook_budget)}{suffix}"
    if len(candidate) > 95:
        candidate = f"{_truncate_clean_text(ep_label, hook_budget)}{suffix}"[:95]

    moments = "\n".join(f"• {b['hindi']}" for b in episode["beats"])
    description = (
        f"{series_name} | {episode['title']} ({episode['english_title']})\n"
        f"Arc: {episode['part_title']}\n"
        f"Hook: {episode['hook']}\n\n"
        f"Episode Breakdown:\n{moments}\n\n"
        f"{episode['next_hook']}\n"
        f"{episode['comment_cta']}\n\n"
        f"{disclosure}"
    )
    pinned_comment = f"{episode['comment_cta']} ({part_tag} — अगला पार्ट देखने के लिए Subscribe करो!)"
    return candidate, description, hashtags, pinned_comment
