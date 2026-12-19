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
    "one-eyed",
    "bearded",
    "round metal shield",
    "gold-red mech helmet",
    "family portrait",
    "blonde woman",
    "स्टीव",
    "डूम",
    "निक फ्यूरी",
    "वांडा",
    "थॉर",
    "लोकी",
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
                if ep["series"] == "secret_wars_predictions":
                    for meta_word in (
                        "प्रेडिक्शन",
                        "रिपोर्ट्स",
                        "क्रिटिक्स",
                        "रूमर",
                        "मेरा मानना",
                        "मेरा अंदाज़ा",
                        "2015 की कॉमिक",
                        "डायरेक्टर",
                    ):
                        self.assertNotIn(
                            meta_word,
                            b["hindi"],
                            f"Explainer word '{meta_word}' leaked into story beat in ep {ep['ep']}",
                        )

            prompts = build_secret_wars_flow_prompts(ep)
            self.assertEqual(len(prompts), 6)
            for p in prompts.values():
                kf_low = p["keyframe_prompt"].lower()
                vp_low = p["video_prompt"].lower()
                for forbidden in FORBIDDEN_VISUAL_TERMS:
                    self.assertNotIn(forbidden, kf_low, f"Forbidden term '{forbidden}' in {ep['series']} ep {ep['ep']} keyframe")
                    self.assertNotIn(forbidden, vp_low, f"Forbidden term '{forbidden}' in {ep['series']} ep {ep['ep']} video")
                for comedy_word in ("funny cartoon", "hilarious cartoon", "comical sweat", "comedy vine boom"):
                    self.assertNotIn(comedy_word, vp_low, f"Unexpected sitcom SFX '{comedy_word}' in {ep['series']} ep {ep['ep']}")

            title, desc, tags, pinned = build_secret_wars_metadata(ep)
            self.assertLessEqual(len(title), 95, f"Title too long ({len(title)}): {title}")
            self.assertIn(f"Part {ep['ep']}/{ep['total_eps']}", title)
            self.assertIn("#Shorts", tags)
            self.assertIn("DramaUnwind Studio", desc)
            self.assertTrue(pinned.strip())
            self.assertNotIn(desc, seen_descriptions, f"Duplicate description on {ep['series']} ep {ep['ep']}")
            seen_descriptions.add(desc)
        self.assertEqual(len(seen_descriptions), 75)

    def test_adapter_clip_subdir_isolation_and_multi_series_tick(self) -> None:
        import json
        import tempfile
        from datetime import datetime, timezone
        from pathlib import Path

        from app.config import Settings
        from app.data import get_episode
        from app.data.secret_wars.adapter import to_episode_adapter
        from app.db import Database
        from app.providers.sharma_niwas_renderer import find_episode_flow_clip
        from app.scheduler.runner import AutomationScheduler

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            settings = Settings.from_env(tmp_root)
            # Clip directory isolation: ep001/ must NOT satisfy sw_pred/ep001/
            sn_dir = settings.flow_clips_dir / "ep001"
            sw_dir = settings.flow_clips_dir / "sw_pred" / "ep001"
            sn_dir.mkdir(parents=True)
            sw_dir.mkdir(parents=True)
            sn_clip = sn_dir / "scene_01.mp4"
            sw_clip = sw_dir / "scene_01.mp4"
            sn_clip.write_bytes(b"0" * 15000)
            sw_clip.write_bytes(b"1" * 15000)

            adapted_pred = to_episode_adapter(get_secret_wars_episode("secret_wars_predictions", 1))
            adapted_saga = to_episode_adapter(get_secret_wars_episode("secret_wars_saga", 1))
            self.assertEqual(adapted_pred["clip_subdir"], "sw_pred")
            self.assertEqual(adapted_saga["clip_subdir"], "sw_saga")
            self.assertEqual(adapted_pred["style_profile"], "mystery")
            self.assertEqual(adapted_pred["ass_style"], "mystery")
            self.assertTrue(adapted_pred["force_tts_voiceover"])
            self.assertEqual(adapted_pred["tts_category"], "mystery")
            self.assertTrue(adapted_saga["force_tts_voiceover"])
            self.assertEqual(find_episode_flow_clip(get_episode(1), 1, settings.flow_clips_dir), sn_clip)
            self.assertEqual(find_episode_flow_clip(adapted_pred, 1, settings.flow_clips_dir), sw_clip)  # type: ignore[arg-type]
            self.assertIsNone(find_episode_flow_clip(adapted_saga, 1, settings.flow_clips_dir))  # type: ignore[arg-type]

            # Multi-series Option 2 scheduler: independent guards + 22h lookahead window
            cfg = {
                "automation_enabled": True,
                "series_mode": "multi_series",
                "require_flow_clips": True,
                "series_require_flow": {
                    "sharma_niwas": True,
                    "secret_wars_predictions": True,
                    "secret_wars_saga": False,
                },
                "publish_time_ist": "13:15",
                "weekly_target": 14,
                "weekly_slots": [
                    {"day": day, "category": "comedy", "time_ist": "13:15", "series": "sharma_niwas"}
                    for day in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
                ] + [
                    {"day": day, "category": "mystery", "time_ist": "19:00", "series": "secret_wars_predictions"}
                    for day in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
                ],
            }
            db = Database(tmp_root / "multi.db")
            db.set_setting("schedule_config", cfg)
            db.set_setting("sharma_niwas_next_ep", 19)
            db.set_setting("secret_wars_predictions_next_ep", 1)

            # 1) Sunday 07:53 IST (02:23 UTC): both Sun 13:15 & Sun 19:00 are within 22h and await clips independently
            morning_utc = datetime(2026, 12, 20, 2, 23, 0, tzinfo=timezone.utc)
            res_am = AutomationScheduler(settings, db).run_tick(allow_upload=False, now_utc=morning_utc)
            self.assertEqual(res_am["mode"], "multi_series")
            self.assertFalse(res_am["triggered_new"])
            by_series = {r["series"]: r for r in res_am["results"]}
            self.assertEqual(by_series["sharma_niwas"]["reason"], "awaiting_flow_clips")
            self.assertEqual(by_series["sharma_niwas"]["episode"], 19)
            self.assertEqual(by_series["secret_wars_predictions"]["reason"], "awaiting_flow_clips")
            self.assertEqual(by_series["secret_wars_predictions"]["episode"], 1)

            # 2) Sunday 14:47 IST (09:17 UTC): Mon 13:15 Sharma Niwas is >22h away (must skip!),
            # while Sun 19:00 Secret Wars is 4h13m away (must check clips!)
            pm_utc = datetime(2026, 12, 20, 9, 17, 0, tzinfo=timezone.utc)
            res_pm = AutomationScheduler(settings, db).run_tick(allow_upload=False, now_utc=pm_utc)
            by_pm = {r["series"]: r for r in res_pm["results"]}
            self.assertEqual(by_pm["secret_wars_predictions"]["reason"], "awaiting_flow_clips")
            self.assertEqual(by_pm["sharma_niwas"]["reason"], "slot_outside_22h_window")


if __name__ == "__main__":
    unittest.main()
