"""Secret Wars Hindi YouTube Shorts series data (15-ep 2027 predictions + 60-ep comic saga)."""

from __future__ import annotations

from typing import Dict, List, Literal, TypedDict

SeriesKey = Literal["secret_wars_predictions", "secret_wars_saga"]


class SecretWarsBeat(TypedDict):
    speaker: str
    hindi: str
    sfx: str
    visual_cue: str
    emotion: str


class SecretWarsEpisodeSpec(TypedDict):
    series: SeriesKey
    ep: int
    total_eps: int
    part: int
    part_title: str
    title: str
    english_title: str
    location: str
    label: str  # e.g. "known_reports", "prediction", "comic_history"
    hook: str
    beats: List[SecretWarsBeat]
    on_screen: str
    next_hook: str
    comment_cta: str


def _b(
    hindi: str,
    visual_cue: str,
    sfx: str = "whoosh",
    emotion: str = "dramatic",
    speaker: str = "Narrator",
) -> SecretWarsBeat:
    return {
        "speaker": speaker,
        "hindi": hindi,
        "sfx": sfx,
        "visual_cue": visual_cue,
        "emotion": emotion,
    }


def get_prediction_episodes() -> List[SecretWarsEpisodeSpec]:
    from app.data.secret_wars.predictions import EPISODES

    eps = list(EPISODES)
    eps.sort(key=lambda e: e["ep"])
    return eps


def get_saga_episodes() -> List[SecretWarsEpisodeSpec]:
    from app.data.secret_wars.saga_part1_3 import EPISODES as PART1_3
    from app.data.secret_wars.saga_part4_6 import EPISODES as PART4_6

    eps = list(PART1_3) + list(PART4_6)
    eps.sort(key=lambda e: e["ep"])
    return eps


def get_secret_wars_episode(series: SeriesKey, ep_num: int) -> SecretWarsEpisodeSpec:
    if series == "secret_wars_predictions":
        mapping: Dict[int, SecretWarsEpisodeSpec] = {e["ep"]: e for e in get_prediction_episodes()}
    elif series == "secret_wars_saga":
        mapping = {e["ep"]: e for e in get_saga_episodes()}
    else:
        raise ValueError(f"Unknown Secret Wars series: {series}")
    if ep_num not in mapping:
        raise KeyError(f"Episode {ep_num} not found in {series}.")
    return mapping[ep_num]
