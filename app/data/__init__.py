"""Complete 100-episode Sharma Niwas series data (Arcs 1 to 5)."""

from __future__ import annotations

from typing import Dict, List, TypedDict


class DialogueBeat(TypedDict):
    speaker: str
    hindi: str
    sfx: str
    reaction: str


class EpisodeSpec(TypedDict):
    ep: int
    arc: int
    arc_title: str
    title: str
    location: str
    hook: str
    beats: List[DialogueBeat]
    next_hook: str
    sign_off: str


def _b(speaker: str, hindi: str, sfx: str = "none", reaction: str = "normal") -> DialogueBeat:
    return {"speaker": speaker, "hindi": hindi, "sfx": sfx, "reaction": reaction}


def get_all_episodes() -> List[EpisodeSpec]:
    from app.data.arc1 import EPISODES as ARC1
    from app.data.arc2 import EPISODES as ARC2
    from app.data.arc3 import EPISODES as ARC3
    from app.data.arc4 import EPISODES as ARC4
    from app.data.arc5 import EPISODES as ARC5

    all_eps = ARC1 + ARC2 + ARC3 + ARC4 + ARC5
    all_eps.sort(key=lambda e: e["ep"])
    return all_eps


def get_episode(ep_num: int) -> EpisodeSpec:
    mapping: Dict[int, EpisodeSpec] = {ep["ep"]: ep for ep in get_all_episodes()}
    if ep_num in mapping:
        return mapping[ep_num]
    from app.data.specials import SPECIAL_EPISODES

    if ep_num in SPECIAL_EPISODES:
        return SPECIAL_EPISODES[ep_num]
    raise KeyError(f"Episode {ep_num} not found (valid range: 1-100 or special 101-102).")
