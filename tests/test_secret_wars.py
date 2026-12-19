"""Validation tests for the Secret Wars Hindi YouTube Shorts series (15 predictions + 60 comic saga)."""

from __future__ import annotations

import re
import unittest

from app.data import get_all_episodes
from app.data.secret_wars import (
    get_prediction_episodes,
    get_saga_episodes,
    get_secret_wars_episode,
)
from app.data.secret_wars.metadata import build_secret_wars_metadata
from app.data.secret_wars.prompts import build_secret_wars_flow_prompts

FORBIDDEN_VISUAL_TERMS = (
    "robert downey",
    "chris evans",
    "pedro pascal",
    "vanessa kirby",
    "chris hemsworth",
    "marvel logo",
    "avengers logo",
    "disney logo",
    "official comic panel",
)

DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")


class SecretWarsSeriesTests(unittest.TestCase):
    def test_sharma_niwas_canonical_queue_untouched(self) -> None:
        self.assertEqual(len(get_all_episodes()), 100)

    def test_episode_counts_and_numbering(self) -> None:
        preds = get_prediction_episodes()
        saga = get_saga_episodes()
        self.assertEqual(len(preds), 15)
        self.assertEqual([e["ep"] for e in preds], list(range(1, 16)))
        self.assertEqual(len(saga), 60)
        self.assertEqual([e["ep"] for e in saga], list(range(1, 61)))

        self.assertEqual(get_secret_wars_episode("secret_wars_predictions", 1)["label"], "known_reports")
        self.assertEqual(get_secret_wars_episode("secret_wars_predictions", 3)["label"], "prediction")
        self.assertEqual(get_secret_wars_episode("secret_wars_saga", 51)["english_title"], "The Hamburger")
        with self.assertRaises(KeyError):
            get_secret_wars_episode("secret_wars_predictions", 16)
        with self.assertRaises(KeyError):
            get_secret_wars_episode("secret_wars_saga", 61)

    def test_hindi_content_length_and_copyright_safety(self) -> None:
        seen_descriptions: set[str] = set()
        for ep in get_prediction_episodes() + get_saga_episodes():
            self.assertEqual(len(ep["beats"]), 6, f"{ep['series']} ep {ep['ep']} must have 6 beats")
            self.assertTrue(DEVANAGARI_RE.search(ep["hook"]), f"Missing Hindi hook in {ep['series']} ep {ep['ep']}")
            self.assertTrue(ep["next_hook"].strip())
            self.assertTrue(ep["comment_cta"].strip())
            self.assertTrue(ep["on_screen"].strip())

            total_words = sum(len(b["hindi"].split()) for b in ep["beats"])
            self.assertGreaterEqual(total_words, 65, f"{ep['series']} ep {ep['ep']} too short ({total_words} words)")
            self.assertLessEqual(total_words, 155, f"{ep['series']} ep {ep['ep']} too long ({total_words} words)")

            for b in ep["beats"]:
                self.assertTrue(DEVANAGARI_RE.search(b["hindi"]))
                self.assertTrue(b["visual_cue"].strip())

            prompts = build_secret_wars_flow_prompts(ep)
            self.assertEqual(len(prompts), 6)
            for p in prompts.values():
                kf_low = p["keyframe_prompt"].lower()
                vp_low = p["video_prompt"].lower()
                for forbidden in FORBIDDEN_VISUAL_TERMS:
                    self.assertNotIn(forbidden, kf_low, f"Forbidden term '{forbidden}' in {ep['series']} ep {ep['ep']} keyframe")
                    self.assertNotIn(forbidden, vp_low, f"Forbidden term '{forbidden}' in {ep['series']} ep {ep['ep']} video")

            title, desc, tags, pinned = build_secret_wars_metadata(ep)
            self.assertLessEqual(len(title), 95, f"Title too long ({len(title)}): {title}")
            self.assertIn(f"Part {ep['ep']}/{ep['total_eps']}", title)
            self.assertIn("#Shorts", tags)
            self.assertIn("DramaUnwind Studio", desc)
            self.assertTrue(pinned.strip())
            self.assertNotIn(desc, seen_descriptions, f"Duplicate description on {ep['series']} ep {ep['ep']}")
            seen_descriptions.add(desc)
        self.assertEqual(len(seen_descriptions), 75)


if __name__ == "__main__":
    unittest.main()
