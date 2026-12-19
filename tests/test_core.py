"""Comprehensive tests for DB, zero-budget quotas, scripts, scheduling, rendering, and QC."""

from __future__ import annotations

import compileall
import json
import subprocess
import sys
import tempfile
import types
import unittest
import wave
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import numpy as np

from app.audio.sfx_and_music import LicenseRegistry, synthesize_music_bed, synthesize_sfx
from app.config import Settings
from app.data import get_all_episodes, get_episode
from app.db import Database
from app.pipeline.orchestrator import build_sharma_niwas_metadata
from app.providers.script_providers import CATEGORIES, GeneratedScript, SceneSpec, ScriptGenerator
from app.providers.sharma_niwas_renderer import (
    BeatTiming,
    build_3d_pixar_prompts,
    build_anime_flow_prompts,
    find_flow_clip_for_beat,
    render_episode_thumbnail,
    render_episode_visuals,
)
from app.providers.tts_providers import GEMINI_VOICE_CAST, GeminiEmotionalTTSAdapter, VoiceoverGenerator, _prepare_hindi_tts_text
from app.providers.visual_providers import Animated2DSceneEngine, ProceduralCinemaEngine
from app.qc.validator import run_quality_checks
from app.scheduler.runner import (
    compute_next_publish_slots,
    export_public_state,
    sync_repo_schedule_config,
)
from app.video.renderer import render_short_video, render_sharma_niwas_episode, resolve_ffmpeg_exe
from app.video.subtitles import write_episode_subtitles, write_subtitles
from app.youtube.uploader import YouTubeUploader


def _create_test_voice_wav(path: Path, duration_sec: float = 36.0) -> Path:
    """Create a synthetic audible voice-band WAV solely for offline pipeline verification."""
    sr = 24000
    n = int(sr * duration_sec)
    t = np.linspace(0.0, duration_sec, n, endpoint=False)
    envelope = 0.5 + 0.5 * np.sin(2 * np.pi * 2.5 * t)
    sig = 0.35 * np.sin(2 * np.pi * 210.0 * t) * envelope
    pcm = (np.clip(sig, -0.95, 0.95) * 32767.0).astype(np.int16)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return path


class DramaUnwindCoreTests(unittest.TestCase):
    def test_all_python_modules_compile(self) -> None:
        root = Path(__file__).resolve().parent.parent / "app"
        self.assertTrue(compileall.compile_dir(str(root), quiet=1))

    def test_quota_guard_and_dedup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = Settings.from_env(root)
            db = Database(root / "test.db")

            self.assertTrue(db.check_and_increment_quota("gemini_free", 2))
            self.assertTrue(db.check_and_increment_quota("gemini_free", 2))
            self.assertFalse(db.check_and_increment_quota("gemini_free", 2))

            gen = ScriptGenerator(settings, db)
            for cat in CATEGORIES:
                story_id, script = gen.generate_unique_script(cat)
                self.assertGreater(story_id, 0)
                self.assertGreaterEqual(len(script.scenes), 3)
                # Verify proper Devanagari Hindi characters exist for clear Hindi TTS
                self.assertRegex(script.full_voiceover_text(), r"[\u0900-\u097F]")
                self.assertIn(".", _prepare_hindi_tts_text("यह टेस्ट है।", for_piper=True))
                if cat in ("mythology", "mystery"):
                    self.assertTrue(len(script.fiction_disclaimer) >= 15)

            # Generate second unique variant per category, then verify duplicate rejection on 3rd offline call
            for cat in CATEGORIES:
                _, script2 = gen.generate_unique_script(cat)
                self.assertTrue(script2.title)
            with self.assertRaises(RuntimeError):
                gen.generate_unique_script("mythology")

    def test_ist_weekly_schedule_slots(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "sched.db")
            cfg = db.get_setting("schedule_config")
            now_utc = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)
            slots = compute_next_publish_slots(cfg, now_utc=now_utc, tz_name="Asia/Kolkata")
            self.assertEqual(len(slots), 8)
            for slot in slots:
                self.assertIn(slot["category"], CATEGORIES)
                self.assertTrue(slot["publish_at_utc"].endswith("Z"))

    def test_audio_license_registry_and_synth(self) -> None:
        reg = LicenseRegistry()
        for cat in CATEGORIES:
            self.assertTrue(reg.is_approved(f"synth_{cat}_bed"))
        self.assertFalse(reg.is_approved("unlicensed_bollywood_track"))

        with tempfile.TemporaryDirectory() as tmp:
            out_bed = Path(tmp) / "bed.wav"
            meta = synthesize_music_bed("science", 4.0, out_bed)
            self.assertTrue(out_bed.exists())
            self.assertEqual(meta["asset_id"], "synth_science_bed")
            sfx = synthesize_sfx("impact", Path(tmp) / "impact.wav")
            self.assertTrue(sfx.exists())

    def test_end_to_end_render_and_qc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = Settings.from_env(root)
            settings.script_provider_order = ["offline_template"]
            db = Database(root / "e2e.db")

            _, script = ScriptGenerator(settings, db).generate_unique_script("science", min_sec=35, max_sec=42)
            # Keep test render brisk (~35s total) while meeting Shorts QC bounds
            for s in script.scenes:
                s.duration_sec = 7.0

            work_dir = root / "work"
            voice_wav = _create_test_voice_wav(work_dir / "voiceover.wav", duration_sec=35.0)
            sub_paths = write_subtitles(script, 35.0, work_dir / "subtitles")

            cinema = ProceduralCinemaEngine()
            clips = [
                cinema.render_scene_clip(
                    category=script.category,
                    scene=sc,
                    out_mp4=work_dir / f"scene_{sc.index}.mp4",
                    story_title=script.title,
                )
                for sc in script.scenes
            ]
            thumb = cinema.render_thumbnail(script, work_dir / "thumbnail.png")
            self.assertTrue(thumb.exists())

            final_mp4 = work_dir / "final_short.mp4"
            render_meta = render_short_video(
                script=script,
                scene_clips=clips,
                voiceover_wav=voice_wav,
                subtitle_ass=sub_paths["ass"],
                out_mp4=final_mp4,
                work_dir=work_dir,
            )
            qc = run_quality_checks(
                video_path=final_mp4,
                subtitle_srt=sub_paths["srt"],
                script=script,
                music_asset_id=render_meta["music_license"]["asset_id"],
                min_duration_sec=30.0,
                max_duration_sec=60.0,
            )
            self.assertTrue(qc.passed, msg=f"QC failures: {qc.failures} | metrics={json.dumps(qc.metrics)}")
            self.assertEqual(qc.metrics["width"], 1080)
            self.assertEqual(qc.metrics["height"], 1920)
            self.assertGreater(qc.metrics["mean_volume_db"], -45.0)

            # Negative QC check: missing/broken video must be rejected
            bad_qc = run_quality_checks(
                video_path=work_dir / "missing.mp4",
                subtitle_srt=sub_paths["srt"],
                script=script,
                music_asset_id="synth_science_bed",
            )
            self.assertFalse(bad_qc.passed)

    def test_resumable_job_state_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "resume.db")
            jid = db.create_job("du-test-001", "comedy", "2026-12-07T13:30:00Z")
            db.update_job(jid, status="in_progress", current_stage="visualizing")
            resumable = db.list_resumable_jobs()
            self.assertEqual(len(resumable), 1)
            self.assertEqual(resumable[0]["job_uid"], "du-test-001")
            self.assertEqual(resumable[0]["current_stage"], "visualizing")

    def test_github_cloud_state_export_and_secret_redaction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "schedule_config.json").write_text(
                json.dumps({"automation_enabled": True, "weekly_target": 2, "weekly_slots": [{"day": "Monday", "category": "mythology", "time_ist": "19:00"}]}),
                encoding="utf-8",
            )
            settings = Settings.from_env(root)
            settings.gemini_api_key = "SUPER_SECRET_GEMINI_KEY_123"
            settings.youtube_token_json = '{"refresh_token": "SUPER_SECRET_REFRESH_TOKEN"}'
            db = Database(root / "cloud.db")

            synced = sync_repo_schedule_config(settings, db)
            self.assertTrue(synced["automation_enabled"])
            self.assertTrue(YouTubeUploader(settings, db).is_authorized())

            out_state = root / "docs" / "state.json"
            export_public_state(settings, db, out_state)
            raw_exported = out_state.read_text(encoding="utf-8")
            self.assertNotIn("SUPER_SECRET_GEMINI_KEY_123", raw_exported)
            self.assertNotIn("SUPER_SECRET_REFRESH_TOKEN", raw_exported)
            parsed = json.loads(raw_exported)
            self.assertTrue(parsed["youtube"]["authorized"])

    def test_sharma_niwas_all_100_episodes_complete(self) -> None:
        episodes = get_all_episodes()
        self.assertEqual([e["ep"] for e in episodes], list(range(1, 101)))
        titles = {e["title"] for e in episodes}
        self.assertEqual(len(titles), 100)
        for ep in episodes:
            self.assertGreaterEqual(len(ep["beats"]), 5)
            self.assertTrue(ep["next_hook"].startswith("Next:"))
            for beat in ep["beats"]:
                self.assertRegex(beat["hindi"], r"[\u0900-\u097F]")
        ep100 = get_episode(100)
        self.assertEqual(ep100["arc"], 5)

    def test_sharma_niwas_2d_sitcom_render_and_qc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work_dir = root / "ep1"
            ep1 = get_episode(1)
            total_dur = 46.0
            timings = []
            cursor = 0.0
            step = (total_dur - 4.0) / len(ep1["beats"])
            for idx, b in enumerate(ep1["beats"], start=1):
                timings.append(
                    BeatTiming(
                        index=idx,
                        speaker=b["speaker"],
                        hindi=b["hindi"],
                        sfx=b["sfx"],
                        reaction=b["reaction"],
                        start_sec=round(cursor, 2),
                        end_sec=round(cursor + step - 0.3, 2),
                    )
                )
                cursor += step

            voice_wav = _create_test_voice_wav(work_dir / "voiceover.wav", duration_sec=total_dur)
            sub_paths = write_episode_subtitles(ep1, timings, total_dur, work_dir / "subtitles")
            vis_mp4 = render_episode_visuals(ep1, timings, total_dur, work_dir / "visual_2d.mp4")
            thumb = render_episode_thumbnail(ep1, work_dir / "thumbnail.png")
            self.assertTrue(thumb.exists())

            final_mp4 = work_dir / "ep01_final.mp4"
            render_meta = render_sharma_niwas_episode(
                episode=ep1,
                timings=timings,
                total_duration_sec=total_dur,
                visual_mp4=vis_mp4,
                voiceover_wav=voice_wav,
                subtitle_ass=sub_paths["ass"],
                out_mp4=final_mp4,
                work_dir=work_dir,
            )
            script = GeneratedScript(
                category="comedy",
                topic_seed="Sharma Niwas Ep 1",
                title=f"Sharma Niwas {ep1['title']}",
                hook=ep1["hook"],
                scenes=[
                    SceneSpec(i, b["hindi"], b["hindi"], "2d", "zoom_in", b["sfx"], step)
                    for i, b in enumerate(ep1["beats"], start=1)
                ],
                description="Sharma Niwas Ep 1",
                hashtags=["#Shorts", "#SharmaNiwas"],
                thumbnail_concept="2D sitcom",
                fiction_disclaimer="Original 2D sitcom",
                provider_used="sharma_niwas_ep_001",
            )
            qc = run_quality_checks(
                video_path=final_mp4,
                subtitle_srt=sub_paths["srt"],
                script=script,
                music_asset_id=render_meta["music_license"]["asset_id"],
                min_duration_sec=40.0,
                max_duration_sec=60.0,
            )
            self.assertTrue(qc.passed, msg=f"QC failures: {qc.failures}")
            self.assertEqual(qc.metrics["width"], 1080)
            self.assertEqual(qc.metrics["height"], 1920)

    def test_flow_clip_ingestion_and_gemini_voice_cast(self) -> None:
        import cv2

        # Every speaker used across all 100 episodes must have a distinct Gemini cast voice
        used_speakers = {b["speaker"] for ep in get_all_episodes() for b in ep["beats"]}
        for sp in used_speakers:
            self.assertIn(sp, GEMINI_VOICE_CAST)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = Settings.from_env(root)
            db = Database(root / "flow.db")
            # Ensure GeminiEmotionalTTSAdapter fails safely when key is absent
            with self.assertRaises(RuntimeError):
                GeminiEmotionalTTSAdapter(settings, db, "ffmpeg").synthesize("नमस्ते", root / "out.wav", speaker="Dadi")

            # Create a dummy Flow AI clip for ep003/scene_01.mp4 and verify lookup + rendering
            ep3 = get_episode(3)
            flow_clip = root / "assets" / "flow_clips" / "ep003" / "scene_01.mp4"
            flow_clip.parent.mkdir(parents=True, exist_ok=True)
            writer = cv2.VideoWriter(str(flow_clip), cv2.VideoWriter_fourcc(*"mp4v"), 15, (360, 640))
            for _ in range(25):
                writer.write(np.full((640, 360, 3), 120, dtype=np.uint8))
            writer.release()

            settings.flow_clips_dir = root / "assets" / "flow_clips"
            found = find_flow_clip_for_beat(ep3, 1, "Ramesh", settings.flow_clips_dir)
            self.assertEqual(found, flow_clip)

            timings = [
                BeatTiming(1, "Ramesh", ep3["beats"][0]["hindi"], "vine_boom", "shock", 0.0, 4.0)
            ]
            out_vis = render_episode_visuals(ep3, timings, 5.0, root / "vis.mp4", settings=settings, db=db)
            self.assertTrue(out_vis.exists())
            logs = db.list_logs(limit=5)
            self.assertTrue(any("Using 1 Flow AI video clip" in l["message"] for l in logs))

    def test_flow_native_audio_lip_sync_pipeline(self) -> None:
        ep1 = get_episode(1)
        ffmpeg_exe = resolve_ffmpeg_exe()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = Settings.from_env(root)
            db = Database(root / "flow_native.db")
            ep_dir = root / "assets" / "flow_clips" / "ep001"
            ep_dir.mkdir(parents=True, exist_ok=True)
            settings.flow_clips_dir = root / "assets" / "flow_clips"

            # Build 7 synthetic 24fps MP4 clips (~7.93s each) with native audio (simulating Flow AI Veo audio clips)
            for idx in range(1, len(ep1["beats"]) + 1):
                clip_mp4 = ep_dir / f"scene_{idx:02d}.mp4"
                subprocess.run(
                    [
                        ffmpeg_exe, "-y",
                        "-f", "lavfi", "-i", "color=c=orange:s=360x640:r=24:d=7.93",
                        "-f", "lavfi", "-i", f"sine=frequency={220 + idx * 25}:duration=7.93",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                        str(clip_mp4),
                    ],
                    capture_output=True, text=True, check=True, timeout=60,
                )

            self.assertAlmostEqual(settings.flow_speed_multiplier, 1.10, places=2)
            anime_prompts = build_anime_flow_prompts(ep1)
            pixar_prompts = build_3d_pixar_prompts(ep1)
            self.assertEqual(len(anime_prompts), len(ep1["beats"]))
            self.assertEqual(len(pixar_prompts), len(ep1["beats"]))
            self.assertIn("Hand-drawn 2D anime comedy illustration", anime_prompts[1]["keyframe_prompt"])
            self.assertIn("9:16 vertical anime frame", anime_prompts[1]["keyframe_prompt"])
            self.assertIn("2D anime comedy animation with Hindi lip-sync dialogue", anime_prompts[1]["video_prompt"])
            self.assertIn(ep1["beats"][0]["hindi"], anime_prompts[1]["video_prompt"])

            work_dir = root / "work"
            vo_res, timings, total_dur = VoiceoverGenerator(settings, db, ffmpeg_exe).synthesize_episode_dialogue(
                ep1, work_dir
            )
            self.assertEqual(vo_res.provider_used, "flow_native_audio")
            self.assertEqual(len(timings), len(ep1["beats"]))
            beat_dur = timings[0].end_sec - timings[0].start_sec
            self.assertAlmostEqual(beat_dur, 7.21, delta=0.15)
            self.assertGreaterEqual(total_dur, 48.0)
            self.assertLessEqual(total_dur, 60.0)

            sub_paths = write_episode_subtitles(ep1, timings, total_dur, work_dir / "subtitles")
            vis_mp4 = render_episode_visuals(
                ep1, timings, total_dur, work_dir / "visual_3d.mp4",
                settings=settings, db=db, voiceover_wav=vo_res.audio_path, native_flow_audio=True,
            )
            final_mp4 = work_dir / "ep01_native_final.mp4"
            render_meta = render_sharma_niwas_episode(
                episode=ep1,
                timings=timings,
                total_duration_sec=total_dur,
                visual_mp4=vis_mp4,
                voiceover_wav=vo_res.audio_path,
                subtitle_ass=sub_paths["ass"],
                out_mp4=final_mp4,
                work_dir=work_dir,
                native_flow_audio=True,
            )
            script = GeneratedScript(
                category="comedy",
                topic_seed="Sharma Niwas Ep 1",
                title=f"Sharma Niwas {ep1['title']}",
                hook=ep1["hook"],
                scenes=[
                    SceneSpec(i, b["hindi"], b["hindi"], "3d", "zoom_in", b["sfx"], 5.5)
                    for i, b in enumerate(ep1["beats"], start=1)
                ],
                description="Ep 1",
                hashtags=["#Shorts", "#SharmaNiwas"],
                thumbnail_concept="3D Flow AI",
                fiction_disclaimer="Original sitcom",
                provider_used="flow_native_audio",
            )
            qc = run_quality_checks(
                video_path=final_mp4,
                subtitle_srt=sub_paths["srt"],
                script=script,
                music_asset_id=render_meta["music_license"]["asset_id"],
                min_duration_sec=30.0,
                max_duration_sec=60.0,
            )
            self.assertTrue(qc.passed, msg=f"Native Flow QC failures: {qc.failures} | metrics={qc.metrics}")
            self.assertEqual(qc.metrics["width"], 1080)
            self.assertEqual(qc.metrics["height"], 1920)
            self.assertGreater(qc.metrics["mean_volume_db"], -40.0)

    def test_require_flow_clips_skips_unstocked_cron_run(self) -> None:
        from app.scheduler.runner import AutomationScheduler

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "schedule_config.json").write_text(
                json.dumps(
                    {
                        "automation_enabled": True,
                        "series_mode": "sharma_niwas",
                        "require_flow_clips": True,
                        "weekly_target": 2,
                        "weekly_slots": [{"day": "Monday", "category": "comedy", "time_ist": "19:00"}],
                    }
                ),
                encoding="utf-8",
            )
            settings = Settings.from_env(root)
            settings.flow_clips_dir = root / "assets" / "flow_clips"
            db = Database(root / "guard.db")
            sync_repo_schedule_config(settings, db)
            db.set_setting("sharma_niwas_next_ep", 6)

            tick = AutomationScheduler(settings, db).run_tick(allow_upload=False)
            self.assertFalse(tick["triggered_new"])
            self.assertEqual(tick["reason"], "awaiting_flow_clips")
            self.assertEqual(tick["episode"], 6)

    def test_youtube_uploader_synthetic_media_and_fallback(self) -> None:
        class FakeHttpError(Exception):
            def __init__(self, status: int, content: bytes) -> None:
                super().__init__(f"HttpError {status}")
                self.resp = types.SimpleNamespace(status=status)
                self.content = content

        class FakeMediaFileUpload:
            def __init__(self, filename: str, chunksize: int = 0, resumable: bool = False, mimetype: str = "") -> None:
                self.filename = filename
                self.chunksize = chunksize
                self.resumable = resumable
                self.mimetype = mimetype

        googleapiclient_mod = types.ModuleType("googleapiclient")
        errors_mod = types.ModuleType("googleapiclient.errors")
        errors_mod.HttpError = FakeHttpError  # type: ignore[attr-defined]
        http_mod = types.ModuleType("googleapiclient.http")
        http_mod.MediaFileUpload = FakeMediaFileUpload  # type: ignore[attr-defined]
        googleapiclient_mod.errors = errors_mod  # type: ignore[attr-defined]
        googleapiclient_mod.http = http_mod  # type: ignore[attr-defined]

        recorded_bodies: list[dict] = []

        class FakeVideosResource:
            def __init__(self, fail_first_synthetic: bool = False) -> None:
                self.fail_first_synthetic = fail_first_synthetic
                self.calls = 0

            def insert(self, part: str, body: dict, media_body: object) -> object:
                # Snapshot body at insert time so post-pop mutations stay visible per attempt
                snapshot = json.loads(json.dumps(body))
                recorded_bodies.append(snapshot)
                outer = self

                class FakeRequest:
                    def next_chunk(self_req) -> tuple[None, dict]:
                        outer.calls += 1
                        if outer.fail_first_synthetic and outer.calls == 1:
                            raise FakeHttpError(400, b'{"error":{"message":"Invalid field containsSyntheticMedia"}}')
                        return None, {"id": f"vid_{outer.calls}"}

                return FakeRequest()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = Settings.from_env(root)
            db = Database(root / "yt_test.db")
            video_a = root / "video_a.mp4"
            video_a.write_bytes(b"fake-mp4-data-a")
            video_b = root / "video_b.mp4"
            video_b.write_bytes(b"fake-mp4-data-b")

            with mock.patch.dict(
                sys.modules,
                {
                    "googleapiclient": googleapiclient_mod,
                    "googleapiclient.errors": errors_mod,
                    "googleapiclient.http": http_mod,
                },
            ):
                uploader = YouTubeUploader(settings, db)
                # (1) Happy path sends containsSyntheticMedia: True and defaultAudioLanguage: "hi"
                fake_videos_ok = FakeVideosResource(fail_first_synthetic=False)
                fake_yt_ok = types.SimpleNamespace(videos=lambda: fake_videos_ok)
                with mock.patch.object(uploader, "_build_service", return_value=fake_yt_ok):
                    res_ok = uploader.upload_video(
                        video_path=video_a,
                        title="Test Upload",
                        description="Test Description",
                        tags=["#Shorts", "#SharmaNiwas"],
                        category="comedy",
                    )
                self.assertEqual(res_ok.video_id, "vid_1")
                self.assertTrue(recorded_bodies[0]["status"]["containsSyntheticMedia"])
                self.assertEqual(recorded_bodies[0]["snippet"]["defaultAudioLanguage"], "hi")
                self.assertEqual(recorded_bodies[0]["snippet"]["defaultLanguage"], "hi")

                # (2) HTTP 400 mentioning containsSyntheticMedia strips it and retries once cleanly
                recorded_bodies.clear()
                fake_videos_retry = FakeVideosResource(fail_first_synthetic=True)
                fake_yt_retry = types.SimpleNamespace(videos=lambda: fake_videos_retry)
                with mock.patch.object(uploader, "_build_service", return_value=fake_yt_retry):
                    res_retry = uploader.upload_video(
                        video_path=video_b,
                        title="Test Retry Upload",
                        description="Test Description",
                        tags=["#Shorts"],
                        category="comedy",
                    )
                self.assertEqual(res_retry.video_id, "vid_2")
                self.assertEqual(len(recorded_bodies), 2)
                self.assertTrue(recorded_bodies[0]["status"]["containsSyntheticMedia"])
                self.assertNotIn("containsSyntheticMedia", recorded_bodies[1]["status"])
                logs = db.list_logs(limit=10)
                self.assertTrue(any(l["level"] == "WARN" and "containsSyntheticMedia" in l["message"] for l in logs))

    def test_ep7_nine_scenes_leading_silence_trim_and_duration_cap(self) -> None:
        ep7 = get_episode(7)
        self.assertEqual(len(ep7["beats"]), 9)
        ffmpeg_exe = resolve_ffmpeg_exe()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = Settings.from_env(root)
            db = Database(root / "ep7_flow.db")
            ep_dir = root / "assets" / "flow_clips" / "ep007"
            ep_dir.mkdir(parents=True, exist_ok=True)
            settings.flow_clips_dir = root / "assets" / "flow_clips"

            # 9 clips x 9.00s each: 0.85s leading silence + 7.25s tone + 0.90s trailing silence
            for idx in range(1, len(ep7["beats"]) + 1):
                clip_mp4 = ep_dir / f"scene_{idx:02d}.mp4"
                subprocess.run(
                    [
                        ffmpeg_exe, "-y",
                        "-f", "lavfi", "-i", "color=c=teal:s=360x640:r=24:d=9.00",
                        "-f", "lavfi", "-i", (
                            f"aevalsrc=0:s=24000:d=0.85[s0];"
                            f"sine=frequency={210 + idx * 20}:sample_rate=24000:duration=7.25[t1];"
                            f"aevalsrc=0:s=24000:d=0.90[s2];"
                            f"[s0][t1][s2]concat=n=3:v=0:a=1"
                        ),
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                        str(clip_mp4),
                    ],
                    capture_output=True, text=True, check=True, timeout=60,
                )

            work_dir = root / "work"
            vo_res, timings, total_dur = VoiceoverGenerator(settings, db, ffmpeg_exe).synthesize_episode_dialogue(
                ep7, work_dir
            )
            self.assertEqual(vo_res.provider_used, "flow_native_audio")
            self.assertEqual(len(timings), 9)
            for bt in timings:
                self.assertGreater(bt.start_trim_sec, 0.0)
            self.assertGreaterEqual(total_dur, 30.0)
            self.assertLessEqual(total_dur, 59.0)

            sub_paths = write_episode_subtitles(ep7, timings, total_dur, work_dir / "subtitles")
            srt_text = sub_paths["srt"].read_text(encoding="utf-8")
            self.assertIn("Subscribe for Part 2!", srt_text)

            vis_mp4 = render_episode_visuals(
                ep7, timings, total_dur, work_dir / "visual_3d.mp4",
                settings=settings, db=db, voiceover_wav=vo_res.audio_path, native_flow_audio=True,
            )
            final_mp4 = work_dir / "ep07_native_final.mp4"
            render_meta = render_sharma_niwas_episode(
                episode=ep7,
                timings=timings,
                total_duration_sec=total_dur,
                visual_mp4=vis_mp4,
                voiceover_wav=vo_res.audio_path,
                subtitle_ass=sub_paths["ass"],
                out_mp4=final_mp4,
                work_dir=work_dir,
                native_flow_audio=True,
            )
            yt_title, yt_desc, yt_tags = build_sharma_niwas_metadata(ep7, 7)
            script = GeneratedScript(
                category="comedy",
                topic_seed="Sharma Niwas Ep 7",
                title=yt_title,
                hook=ep7["hook"],
                scenes=[
                    SceneSpec(i, b["hindi"], b["hindi"], "2d", "zoom_in", b["sfx"], 5.5)
                    for i, b in enumerate(ep7["beats"], start=1)
                ],
                description=yt_desc,
                hashtags=yt_tags,
                thumbnail_concept="2D Flow AI",
                fiction_disclaimer="Original 2D sitcom",
                provider_used="flow_native_audio",
            )
            qc = run_quality_checks(
                video_path=final_mp4,
                subtitle_srt=sub_paths["srt"],
                script=script,
                music_asset_id=render_meta["music_license"]["asset_id"],
                min_duration_sec=30.0,
                max_duration_sec=60.0,
            )
            self.assertTrue(qc.passed, msg=f"Ep 7 QC failures: {qc.failures} | metrics={qc.metrics}")
            self.assertGreaterEqual(qc.metrics["duration_sec"], 30.0)
            self.assertLessEqual(qc.metrics["duration_sec"], 60.0)

    def test_pipeline_workflow_concurrency_and_retry_loops(self) -> None:
        wf_path = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "pipeline.yml"
        wf_text = wf_path.read_text(encoding="utf-8")
        self.assertIn("concurrency:", wf_text)
        self.assertIn("group: dramaunwind-pipeline", wf_text)
        self.assertIn("cancel-in-progress: false", wf_text)
        self.assertIn("git pull --rebase origin main || true", wf_text)
        self.assertIn("for i in 1 2 3; do", wf_text)
        self.assertIn("git push -f origin automation-state-tmp:automation-state && break", wf_text)

    def test_sharma_niwas_metadata_and_ypp_compliance(self) -> None:
        seen_descriptions: set[str] = set()
        for ep in get_all_episodes():
            title, desc, tags = build_sharma_niwas_metadata(ep, ep["ep"])
            self.assertLessEqual(len(title), 95)
            self.assertIn(f"Ep {ep['ep']}", title)
            self.assertIn("Sharma Niwas #Shorts", title)
            self.assertIn(ep["title"], desc)
            self.assertIn(f"Arc {ep['arc']}: {ep['arc_title']}", desc)
            self.assertIn(ep["next_hook"], desc)
            self.assertIn("Original fictional 2D anime comedy story & script created by DramaUnwind Studio.", desc)
            for tag in ("#Shorts", "#SharmaNiwas", "#DramaUnwindStudio", "#HindiComedy", "#AnimeComedy"):
                self.assertIn(tag, tags)
            seen_descriptions.add(desc)
        self.assertEqual(len(seen_descriptions), 100)

    def test_daily_single_slot_1315_ist_schedule(self) -> None:
        from app.scheduler.runner import AutomationScheduler, select_next_open_slot

        root = Path(__file__).resolve().parent.parent
        cfg = json.loads((root / "schedule_config.json").read_text(encoding="utf-8"))
        # Option 2 A/B test schedule: 7x 13:15 IST (Sharma Niwas) + 7x 19:00 IST (Secret Wars Predictions)
        self.assertEqual(cfg["publish_time_ist"], "13:15")
        self.assertEqual(cfg["weekly_target"], 14)
        self.assertEqual(cfg["series_mode"], "multi_series")
        self.assertEqual(len(cfg["weekly_slots"]), 14)
        sn_slots = [s for s in cfg["weekly_slots"] if s.get("series") == "sharma_niwas"]
        sw_slots = [s for s in cfg["weekly_slots"] if s.get("series") == "secret_wars_predictions"]
        self.assertEqual(len(sn_slots), 7)
        self.assertEqual(len(sw_slots), 7)
        self.assertTrue(all(slot["time_ist"] == "13:15" for slot in sn_slots))
        self.assertTrue(all(slot["time_ist"] == "19:00" for slot in sw_slots))

        # Check slot ordering on Saturday evening (20:00 IST / 14:30 UTC) -> Sun 13:15 IST then Sun 19:00 IST
        now_utc = datetime(2026, 12, 19, 14, 30, 0, tzinfo=timezone.utc)
        slots = compute_next_publish_slots(cfg, now_utc=now_utc, tz_name="Asia/Kolkata")
        self.assertEqual(len(slots), 14)
        self.assertEqual(slots[0]["publish_at_utc"], "2026-12-20T07:45:00Z")  # Sunday 13:15 IST (Sharma Niwas)
        self.assertEqual(slots[0]["series"], "sharma_niwas")
        self.assertEqual(slots[1]["publish_at_utc"], "2026-12-20T13:30:00Z")  # Sunday 19:00 IST (Secret Wars)
        self.assertEqual(slots[1]["series"], "secret_wars_predictions")

        wf_text = (root / ".github" / "workflows" / "pipeline.yml").read_text(encoding="utf-8")
        self.assertIn('- cron: "23 2 * * *"', wf_text)
        self.assertIn('- cron: "41 4 * * *"', wf_text)
        self.assertIn('- cron: "17 9 * * *"', wf_text)
        self.assertIn("series:", wf_text)
        self.assertIn("publish_at_utc:", wf_text)

        # Single-series legacy backup cron guard still works cleanly
        single_cfg = {
            "automation_enabled": True,
            "series_mode": "sharma_niwas",
            "require_flow_clips": True,
            "publish_time_ist": "13:15",
            "weekly_target": 7,
            "weekly_slots": [{"day": s["day"], "category": "comedy", "time_ist": "13:15"} for s in sn_slots],
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            settings = Settings.from_env(tmp_root)
            db = Database(tmp_root / "daily_guard.db")
            db.set_setting("schedule_config", single_cfg)
            upcoming = compute_next_publish_slots(single_cfg, tz_name=settings.youtube_default_timezone)
            job_id = db.create_job(job_uid="guard-job-1", category="comedy", scheduled_publish_at=upcoming[0]["publish_at_utc"])
            db.update_job(job_id, status="completed", current_stage="scheduled_public")
            tick = AutomationScheduler(settings, db).run_tick(allow_upload=False)
            self.assertFalse(tick["triggered_new"])
            self.assertEqual(tick["reason"], "next_slot_already_prepared")

    def test_dual_viral_slots_never_collide_on_manual_runs(self) -> None:
        from app.scheduler.runner import select_next_open_slot

        cfg = {
            "weekly_target": 14,
            "weekly_slots": [
                {"day": "Sunday", "category": "comedy", "time_ist": "13:15"},
                {"day": "Sunday", "category": "comedy", "time_ist": "20:15"},
            ],
        }
        # Simulate triggering at 22:00 IST (16:30 UTC) on Saturday before Sunday's two slots
        now_utc = datetime(2026, 12, 12, 16, 30, 0, tzinfo=timezone.utc)
        slots = compute_next_publish_slots(cfg, now_utc=now_utc, tz_name="Asia/Kolkata")
        self.assertGreaterEqual(len(slots), 2)
        self.assertEqual(slots[0]["publish_at_utc"], "2026-12-13T07:45:00Z")  # 13:15 IST lunch peak
        self.assertEqual(slots[1]["publish_at_utc"], "2026-12-13T14:45:00Z")  # 20:15 IST prime evening peak

        first = select_next_open_slot(slots, [])
        self.assertIsNotNone(first)
        self.assertEqual(first["publish_at_utc"], "2026-12-13T07:45:00Z")

        # Second video in the same session must pick the 20:15 IST slot instead of colliding at 13:15 IST
        second = select_next_open_slot(
            slots,
            [{"scheduled_publish_at": first["publish_at_utc"], "status": "completed"}],
        )
        self.assertIsNotNone(second)
        self.assertEqual(second["publish_at_utc"], "2026-12-13T14:45:00Z")
        self.assertNotEqual(first["publish_at_utc"], second["publish_at_utc"])

    def test_doomsday_special_episodes_101_102_preserve_queue(self) -> None:
        from app.providers.sharma_niwas_renderer import build_anime_flow_prompts

        self.assertEqual(len(get_all_episodes()), 100)
        for ep_num in (101, 102):
            ep = get_episode(ep_num)
            self.assertEqual(ep["ep"], ep_num)
            self.assertEqual(len(ep["beats"]), 6)
            title, desc, tags = build_sharma_niwas_metadata(ep, ep_num)
            self.assertLessEqual(len(title), 95)
            self.assertIn("#AvengersDoomsday", tags)
            self.assertIn("Doomsday", title + " " + desc)
            prompts = build_anime_flow_prompts(ep)
            self.assertEqual(len(prompts), 6)

    def test_early_manual_publish_reconciles_and_frees_slot(self) -> None:
        from app.scheduler.runner import select_next_open_slot
        from app.youtube.uploader import YouTubeUploader

        cfg = json.loads((Path(__file__).resolve().parent.parent / "schedule_config.json").read_text(encoding="utf-8"))
        now_utc = datetime(2026, 12, 17, 14, 50, 0, tzinfo=timezone.utc)
        slots = compute_next_publish_slots(cfg, now_utc=now_utc, tz_name="Asia/Kolkata")
        tomorrow_utc = slots[0]["publish_at_utc"]
        self.assertEqual(tomorrow_utc, "2026-12-18T07:45:00Z")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            settings = Settings.from_env(tmp_root)
            db = Database(tmp_root / "reconcile.db")
            jid = db.create_job(job_uid="sn-ep102-test", category="comedy", scheduled_publish_at=tomorrow_utc)
            db.update_job(
                jid,
                status="completed",
                current_stage="scheduled_public",
                youtube_video_id="IYT315ZogIc",
            )
            # Before reconciliation, tomorrow's 13:15 IST slot appears taken so next open slot shifts to slots[1]
            before_open = select_next_open_slot(slots, db.list_jobs(limit=10))
            self.assertNotEqual(before_open["publish_at_utc"], tomorrow_utc)
            self.assertEqual(before_open["publish_at_utc"], slots[1]["publish_at_utc"])

            uploader = YouTubeUploader(settings, db)
            job = db.get_job(jid)
            reconciled = uploader._reconcile_early_publish(
                job,
                {
                    "id": "IYT315ZogIc",
                    "status": {"privacyStatus": "public"},
                    "snippet": {"publishedAt": "2026-12-17T14:49:12Z"},
                },
                now_utc,
            )
            self.assertTrue(reconciled)
            updated_job = db.get_job(jid)
            self.assertEqual(updated_job["current_stage"], "published_public")
            self.assertEqual(updated_job["scheduled_publish_at"], "2026-12-17T14:49:12Z")

            # After reconciliation, tomorrow's Fri Dec 18 13:15 IST slot is free again
            after_open = select_next_open_slot(slots, db.list_jobs(limit=10))
            self.assertEqual(after_open["publish_at_utc"], tomorrow_utc)


if __name__ == "__main__":
    unittest.main()
