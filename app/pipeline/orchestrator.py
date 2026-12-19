"""Crash-resumable orchestrator running script -> voice -> visuals -> render -> QC -> YouTube."""

from __future__ import annotations

import json
import unicodedata
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.config import Settings
from app.data import get_episode
from app.db import Database
from app.providers.script_providers import GeneratedScript, SceneSpec, ScriptGenerator
from app.providers.sharma_niwas_renderer import render_episode_thumbnail, render_episode_visuals
from app.providers.tts_providers import VoiceoverGenerator
from app.providers.visual_providers import SceneVisualAsset, VisualGenerator
from app.qc.validator import run_quality_checks
from app.video.renderer import render_short_video, render_sharma_niwas_episode, resolve_ffmpeg_exe
from app.video.subtitles import write_episode_subtitles, write_subtitles
from app.youtube.uploader import YouTubeUploader, compute_upload_hash


def _truncate_clean_text(text: str, max_len: int) -> str:
    """Truncate Unicode/Devanagari text cleanly on a word boundary without splitting combining marks."""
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
    cut = cut.rstrip(" ,;:-—–।?!")
    return f"{cut}…" if cut else clean[:budget]


def build_sharma_niwas_metadata(episode: Dict[str, Any], episode_number: int) -> Tuple[str, str, List[str]]:
    """Build high-CTR Shorts title (<=95 chars) and unique YPP-compliant description + hashtags."""
    is_special = episode_number > 100 or int(episode.get("arc", 1)) == 0
    if is_special:
        base_suffix = " | Doomsday Special | Sharma Niwas #Shorts"
        ep_short = episode["title"].split("–", 1)[-1].strip() if "–" in episode["title"] else episode["title"]
        hook_budget = max(14, 95 - len(f"{ep_short} | Sharma Niwas #Shorts") - 3)
        hook_clean = _truncate_clean_text(episode["hook"], hook_budget)
        yt_title = f"{ep_short} — {hook_clean} | Sharma Niwas #Shorts"
        if len(yt_title) > 95:
            yt_title = f"{_truncate_clean_text(episode['hook'], max(12, 95 - len(base_suffix)))}{base_suffix}"[:95]
    else:
        base_suffix = f" | Ep {episode_number} | Sharma Niwas #Shorts"
        ep_short = episode["title"].split("–", 1)[-1].strip() if "–" in episode["title"] else episode["title"]
        prefix = f"{ep_short}: "
        hook_budget = 95 - len(prefix) - len(base_suffix)
        if hook_budget >= 20:
            yt_title = f"{prefix}{_truncate_clean_text(episode['hook'], hook_budget)}{base_suffix}"
        else:
            yt_title = f"{_truncate_clean_text(episode['hook'], max(12, 95 - len(base_suffix)))}{base_suffix}"
        if len(yt_title) > 95:
            yt_title = f"{_truncate_clean_text(episode['hook'], max(12, 95 - len(base_suffix)))}{base_suffix}"[:95]

    speakers = list(dict.fromkeys(b["speaker"] for b in episode["beats"]))
    scene_highlights = "\n".join(f"• {b['speaker']}: {b['hindi']}" for b in episode["beats"])
    hashtags = [
        "#Shorts",
        "#SharmaNiwas",
        "#DramaUnwindStudio",
        "#HindiComedy",
        "#AnimeComedy",
        "#DesiComedy",
        "#IndianSitcom",
        "#FunnyShorts",
        "#HindiCartoon",
        "#MiddleClassFamily",
    ]
    char_tag_map = {
        "Dadi": "#DadiComedy",
        "Sunita": "#IndianMom",
        "Ramesh": "#IndianDad",
        "Tripathi": "#SocietyDrama",
        "Pinky": "#AuntyGossip",
        "Pintu": "#DesiStartup",
        "Golu": "#IndianKids",
        "Moti": "#DogComedy",
    }
    for sp in speakers:
        tag = char_tag_map.get(sp)
        if tag and tag not in hashtags and len(hashtags) < 14:
            hashtags.append(tag)
    if is_special:
        hashtags = hashtags[:11] + ["#AvengersDoomsday", "#Doomsday", "#MarvelIndia"]
    if "Dadi" in speakers:
        comment_prompt = "💬 आपके घर में भी ऐसी ही सैवेज दादी हैं क्या? कमेंट में बताओ!"
    elif "Sunita" in speakers and "Pinky" in speakers:
        comment_prompt = "💬 सुनीता मम्मी vs पिंकी आंटी — इस जंग में आप किसकी टीम में हो? कमेंट करो!"
    elif "Tripathi" in speakers:
        comment_prompt = "💬 क्या आपकी सोसायटी में भी ऐसे ही अंकल हैं? कमेंट में नाम (या 'हाँ') लिखो!"
    elif "Pintu" in speakers:
        comment_prompt = "💬 पिंटू का ये आइडिया हिट होगा या फ्लॉप? कमेंट में 1-10 रेट करो!"
    else:
        comment_prompt = "💬 इस एपिसोड का सबसे फनी डायलॉग कौन सा लगा? कमेंट में बताओ!"
    arc_label = (
        episode["arc_title"]
        if is_special
        else f"Arc {episode['arc']}: {episode['arc_title']}"
    )
    description = (
        f"{episode['title']} | {arc_label}\n"
        f"Hook: {episode['hook']}\n"
        f"Characters: {', '.join(speakers)} ({len(episode['beats'])} scenes)\n\n"
        f"{comment_prompt}\n\n"
        f"Episode Moments:\n{scene_highlights}\n\n"
        f"{episode['next_hook']}\n\n"
        "Original fictional 2D anime comedy story & script created by DramaUnwind Studio."
    )
    return yt_title, description, hashtags


def _reconstruct_script(story_row: Dict[str, Any]) -> GeneratedScript:
    raw = json.loads(story_row["script_json"])
    scenes = [SceneSpec(**s) for s in raw["scenes"]]
    return GeneratedScript(
        category=raw["category"],
        topic_seed=raw["topic_seed"],
        title=raw["title"],
        hook=raw["hook"],
        scenes=scenes,
        description=raw["description"],
        hashtags=raw["hashtags"],
        thumbnail_concept=raw["thumbnail_concept"],
        fiction_disclaimer=raw["fiction_disclaimer"],
        provider_used=raw["provider_used"],
    )


class PipelineOrchestrator:
    """Executes and resumes end-to-end Shorts production jobs safely."""

    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db
        self.settings.ensure_directories()

    def _notify(self, title: str, message: str) -> None:
        self.db.log_event("INFO", "notifier", f"{title}: {message}")
        if not self.settings.notify_webhook_url:
            return
        try:
            body = json.dumps({"content": f"**DramaUnwind Studio — {title}**\n{message}"}).encode("utf-8")
            req = urllib.request.Request(
                self.settings.notify_webhook_url,
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=10)
        except Exception as exc:
            self.db.log_event("WARN", "notifier", "Webhook notification failed", {"error": str(exc)})

    def create_and_run_job(
        self,
        category: str,
        scheduled_publish_at_utc: str,
        topic_seed: Optional[str] = None,
        allow_upload: bool = True,
    ) -> Dict[str, Any]:
        job_uid = f"du-{uuid.uuid4().hex[:10]}"
        job_id = self.db.create_job(job_uid, category, scheduled_publish_at_utc)
        return self.run_job(job_id, topic_seed=topic_seed, allow_upload=allow_upload)

    def resume_pending_jobs(self, allow_upload: bool = True) -> int:
        resumed = 0
        for job in self.db.list_resumable_jobs():
            self.run_job(job["id"], allow_upload=allow_upload)
            resumed += 1
        return resumed

    def run_job(
        self,
        job_id: int,
        topic_seed: Optional[str] = None,
        allow_upload: bool = True,
    ) -> Dict[str, Any]:
        job = self.db.get_job(job_id)
        if not job:
            raise KeyError(f"Job {job_id} not found.")

        work_dir = self.settings.output_dir / job["job_uid"]
        work_dir.mkdir(parents=True, exist_ok=True)
        sched_cfg = self.db.get_setting("schedule_config", {})
        min_dur = int(sched_cfg.get("min_duration_sec", 35))
        max_dur = int(sched_cfg.get("max_duration_sec", 58))

        self.db.update_job(job_id, status="in_progress", error_message="")
        try:
            # Stage 1: Script Generation (resumable via story_id)
            if not job.get("story_id"):
                self.db.update_job(job_id, current_stage="scripting")
                story_id, script = ScriptGenerator(self.settings, self.db).generate_unique_script(
                    job["category"], topic_seed=topic_seed, min_sec=min_dur, max_sec=max_dur
                )
                (work_dir / "script.json").write_text(
                    json.dumps(script.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8"
                )
                self.db.update_job(job_id, story_id=story_id)
                job = self.db.get_job(job_id) or job
            else:
                story_rows = [r for r in self.db.list_recent_stories(limit=200) if r["id"] == job["story_id"]]
                if not story_rows:
                    raise RuntimeError(f"Referenced story {job['story_id']} missing from DB.")
                script = _reconstruct_script(story_rows[0])

            # Stage 2: Voiceover Generation
            ffmpeg_exe = resolve_ffmpeg_exe()
            voice_path = Path(job["voice_path"]) if job.get("voice_path") else work_dir / "voiceover.wav"
            if not voice_path.exists():
                self.db.update_job(job_id, current_stage="voicing")
                vo_res = VoiceoverGenerator(self.settings, self.db, ffmpeg_exe).generate(
                    script.full_voiceover_text(), voice_path, category=script.category
                )
                self.db.update_job(job_id, voice_path=str(vo_res.audio_path))
                voice_dur = vo_res.duration_sec
            else:
                from app.video.renderer import probe_media_info

                voice_dur = float(probe_media_info(voice_path, ffmpeg_exe)["duration_sec"])

            # Stage 3: Subtitles
            subs_dir = work_dir / "subtitles"
            srt_path = Path(job["subtitle_path"]) if job.get("subtitle_path") else subs_dir / "subtitles.srt"
            ass_path = subs_dir / "subtitles.ass"
            if not srt_path.exists() or not ass_path.exists():
                self.db.update_job(job_id, current_stage="subtitling")
                sub_paths = write_subtitles(script, voice_dur, subs_dir)
                srt_path, ass_path = sub_paths["srt"], sub_paths["ass"]
                self.db.update_job(job_id, subtitle_path=str(srt_path))

            # Stage 4: Visuals
            manifest_raw = job.get("visual_manifest_json")
            thumb_path = work_dir / "thumbnail.png"
            if not manifest_raw:
                self.db.update_job(job_id, current_stage="visualizing")
                clips, thumb_path = VisualGenerator(self.settings, self.db).generate_all_scenes(script, work_dir)
                manifest = [
                    {
                        "scene_index": c.scene_index,
                        "clip_path": str(c.clip_path),
                        "duration_sec": c.duration_sec,
                        "provider_used": c.provider_used,
                    }
                    for c in clips
                ]
                self.db.update_job(job_id, visual_manifest_json=json.dumps(manifest))
            else:
                clips = [
                    SceneVisualAsset(
                        scene_index=m["scene_index"],
                        clip_path=Path(m["clip_path"]),
                        duration_sec=float(m["duration_sec"]),
                        provider_used=m["provider_used"],
                    )
                    for m in json.loads(manifest_raw)
                ]

            # Stage 5 & 6: Video Render + Quality Control (with automatic render retry)
            final_mp4 = work_dir / f"{job['job_uid']}_final.mp4"
            qc_report_dict: Dict[str, Any] = {}
            for attempt in range(2):
                self.db.update_job(job_id, current_stage="rendering")
                render_meta = render_short_video(
                    script=script,
                    scene_clips=clips,
                    voiceover_wav=voice_path,
                    subtitle_ass=ass_path,
                    out_mp4=final_mp4,
                    work_dir=work_dir,
                )
                self.db.update_job(job_id, current_stage="qc_checking", video_path=str(final_mp4))
                qc = run_quality_checks(
                    video_path=final_mp4,
                    subtitle_srt=srt_path,
                    script=script,
                    music_asset_id=render_meta["music_license"]["asset_id"],
                    min_duration_sec=max(25.0, float(min_dur) - 5.0),
                    max_duration_sec=min(60.0, float(max_dur) + 2.0),
                )
                qc_report_dict = qc.to_dict()
                self.db.update_job(job_id, qc_report_json=json.dumps(qc_report_dict))
                if qc.passed:
                    break
                if attempt == 0:
                    self.db.log_event("WARN", "qc", "QC failed, retrying render once", qc_report_dict)
                else:
                    raise RuntimeError("Quality Control rejected rendered video: " + ", ".join(qc.failures))

            # Stage 7: YouTube Upload
            uploader = YouTubeUploader(self.settings, self.db)
            if not allow_upload or not uploader.is_authorized():
                self.db.update_job(job_id, status="ready_for_upload", current_stage="ready_for_upload")
                self._notify("Ready for Upload", f"Job {job['job_uid']} ({script.title}) passed QC.")
                return self.db.get_job(job_id) or {}

            self.db.update_job(job_id, current_stage="uploading")
            upload_hash = compute_upload_hash(final_mp4, script.title)
            up_res = uploader.upload_video(
                video_path=final_mp4,
                title=script.title,
                description=f"{script.description}\n\n{' '.join(script.hashtags)}",
                tags=script.hashtags,
                category=script.category,
                publish_at_utc_iso=job["scheduled_publish_at"],
                thumbnail_path=thumb_path if thumb_path.exists() else None,
            )
            self.db.update_job(
                job_id,
                status="completed",
                current_stage="scheduled_public",
                youtube_video_id=up_res.video_id,
                youtube_url=up_res.video_url,
                upload_hash=upload_hash,
            )
            self._notify("Upload Scheduled", f"{script.title} -> {up_res.video_url}")
            return self.db.get_job(job_id) or {}

        except Exception as exc:
            current = self.db.get_job(job_id) or job
            self.db.update_job(
                job_id,
                status="failed",
                retry_count=int(current.get("retry_count", 0)) + 1,
                error_message=str(exc),
            )
            self.db.log_event("ERROR", "pipeline", f"Job {job['job_uid']} failed", {"error": str(exc)})
            self._notify("Pipeline Failed", f"Job {job['job_uid']}: {exc}")
            return self.db.get_job(job_id) or {}

    def run_sharma_niwas_episode(
        self,
        episode_number: int,
        scheduled_publish_at_utc: str,
        allow_upload: bool = True,
    ) -> Dict[str, Any]:
        """Produce, QC, and schedule one episode (1-100) of the Sharma Niwas 2D sitcom series."""
        episode = get_episode(episode_number)
        job_uid = f"sn-ep{episode_number:03d}-{uuid.uuid4().hex[:6]}"
        job_id = self.db.create_job(job_uid, "comedy", scheduled_publish_at_utc)
        work_dir = self.settings.output_dir / job_uid
        work_dir.mkdir(parents=True, exist_ok=True)
        self.db.update_job(job_id, status="in_progress", current_stage="scripting")

        try:
            scenes = [
                SceneSpec(
                    index=i,
                    narration=b["hindi"],
                    subtitle_text=b["hindi"],
                    visual_prompt=f"Sharma Niwas {episode['location']} {b['speaker']}",
                    camera_motion="zoom_in",
                    sfx_cue=b["sfx"],
                    duration_sec=6.0,
                )
                for i, b in enumerate(episode["beats"], start=1)
            ]
            yt_title, yt_description, yt_hashtags = build_sharma_niwas_metadata(episode, episode_number)
            script = GeneratedScript(
                category="comedy",
                topic_seed=f"Sharma Niwas Ep {episode_number}",
                title=yt_title[:95],
                hook=episode["hook"],
                scenes=scenes,
                description=yt_description,
                hashtags=yt_hashtags,
                thumbnail_concept=f"2D cartoon thumbnail for {episode['title']}",
                fiction_disclaimer="Sharma Niwas is an original 2D animated fictional family sitcom by DramaUnwind Studio.",
                provider_used=f"sharma_niwas_ep_{episode_number:03d}",
            )
            c_hash = script.content_hash()
            if not self.db.story_hash_exists(c_hash):
                story_id = self.db.save_story(
                    "comedy",
                    script.topic_seed,
                    script.title,
                    script.hook,
                    c_hash,
                    script.to_dict(),
                    script.provider_used,
                )
            else:
                existing = [r for r in self.db.list_recent_stories(limit=120) if r["content_hash"] == c_hash]
                story_id = existing[0]["id"] if existing else None
            if story_id:
                self.db.update_job(job_id, story_id=story_id)
            (work_dir / "script.json").write_text(json.dumps(script.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")

            # Stage 2: Native Flow AI dialogue audio OR per-character Hindi voice synthesis
            self.db.update_job(job_id, current_stage="voicing")
            ffmpeg_exe = resolve_ffmpeg_exe()
            vo_res, timings, total_dur = VoiceoverGenerator(self.settings, self.db, ffmpeg_exe).synthesize_episode_dialogue(
                episode, work_dir
            )
            is_flow_native = vo_res.provider_used == "flow_native_audio"
            self.db.update_job(job_id, voice_path=str(vo_res.audio_path))

            # Stage 3: Millisecond-synced Hindi captions
            self.db.update_job(job_id, current_stage="subtitling")
            sub_paths = write_episode_subtitles(episode, timings, total_dur, work_dir / "subtitles")
            self.db.update_job(job_id, subtitle_path=str(sub_paths["srt"]))

            # Stage 4: Flow AI native video OR 3D Pixar-style AI + 2.5D meme animation
            self.db.update_job(job_id, current_stage="visualizing")
            raw_visual_mp4 = render_episode_visuals(
                episode,
                timings,
                total_dur,
                work_dir / "visual_3d.mp4",
                settings=self.settings,
                db=self.db,
                voiceover_wav=vo_res.audio_path,
                native_flow_audio=is_flow_native,
            )
            hero_img = next(work_dir.glob("scene_*_horde.webp"), None) or next(work_dir.glob("scene_*_hf.png"), None)
            thumb_path = render_episode_thumbnail(episode, work_dir / "thumbnail.png", hero_image=hero_img)

            # Stage 5 & 6: Final render with meme SFX + QC
            final_mp4 = work_dir / f"{job_uid}_final.mp4"
            self.db.update_job(job_id, current_stage="rendering")
            render_meta = render_sharma_niwas_episode(
                episode=episode,
                timings=timings,
                total_duration_sec=total_dur,
                visual_mp4=raw_visual_mp4,
                voiceover_wav=vo_res.audio_path,
                subtitle_ass=sub_paths["ass"],
                out_mp4=final_mp4,
                work_dir=work_dir,
                native_flow_audio=is_flow_native,
            )
            self.db.update_job(job_id, current_stage="qc_checking", video_path=str(final_mp4))
            qc = run_quality_checks(
                video_path=final_mp4,
                subtitle_srt=sub_paths["srt"],
                script=script,
                music_asset_id=render_meta["music_license"]["asset_id"],
                min_duration_sec=30.0,
                max_duration_sec=60.0,
            )
            self.db.update_job(job_id, qc_report_json=json.dumps(qc.to_dict()))
            if not qc.passed:
                raise RuntimeError("Quality Control rejected Sharma Niwas episode: " + ", ".join(qc.failures))

            # Stage 7: YouTube upload
            uploader = YouTubeUploader(self.settings, self.db)
            if not allow_upload or not uploader.is_authorized():
                self.db.update_job(job_id, status="ready_for_upload", current_stage="ready_for_upload")
                return self.db.get_job(job_id) or {}

            self.db.update_job(job_id, current_stage="uploading")
            upload_hash = compute_upload_hash(final_mp4, script.title)
            up_res = uploader.upload_video(
                video_path=final_mp4,
                title=script.title,
                description=f"{script.description}\n\n{' '.join(script.hashtags)}",
                tags=script.hashtags,
                category="comedy",
                publish_at_utc_iso=scheduled_publish_at_utc,
                thumbnail_path=thumb_path if thumb_path.exists() else None,
            )
            self.db.update_job(
                job_id,
                status="completed",
                current_stage="scheduled_public",
                youtube_video_id=up_res.video_id,
                youtube_url=up_res.video_url,
                upload_hash=upload_hash,
            )
            if episode_number <= 100 and episode_number >= int(self.db.get_setting("sharma_niwas_next_ep", 1)):
                self.db.set_setting("sharma_niwas_next_ep", min(101, episode_number + 1))
            self._notify("Sharma Niwas Scheduled", f"{episode['title']} -> {up_res.video_url}")
            return self.db.get_job(job_id) or {}

        except Exception as exc:
            self.db.update_job(job_id, status="failed", retry_count=1, error_message=str(exc))
            self.db.log_event("ERROR", "pipeline", f"Sharma Niwas Ep {episode_number} failed", {"error": str(exc)})
            self._notify("Pipeline Failed", f"Sharma Niwas Ep {episode_number}: {exc}")
            return self.db.get_job(job_id) or {}

    def run_secret_wars_episode(
        self,
        series: str,
        episode_number: int,
        scheduled_publish_at_utc: str,
        allow_upload: bool = True,
    ) -> Dict[str, Any]:
        """Produce, QC, and schedule one episode of Secret Wars (15 predictions or 60 comic saga)."""
        from app.data.secret_wars import get_secret_wars_episode
        from app.data.secret_wars.adapter import to_episode_adapter
        from app.data.secret_wars.metadata import build_secret_wars_metadata

        sw_ep = get_secret_wars_episode(series, episode_number)  # type: ignore[arg-type]
        adapted = to_episode_adapter(sw_ep)
        prefix = "swp" if series == "secret_wars_predictions" else "sws"
        next_ep_key = f"{series}_next_ep"
        max_ep = sw_ep["total_eps"]

        job_uid = f"{prefix}-ep{episode_number:03d}-{uuid.uuid4().hex[:6]}"
        job_id = self.db.create_job(job_uid, "mystery", scheduled_publish_at_utc)
        work_dir = self.settings.output_dir / job_uid
        work_dir.mkdir(parents=True, exist_ok=True)
        self.db.update_job(job_id, status="in_progress", current_stage="scripting")

        try:
            scenes = [
                SceneSpec(
                    index=i,
                    narration=b["hindi"],
                    subtitle_text=b["hindi"],
                    visual_prompt=b["visual_cue"],
                    camera_motion="zoom_in",
                    sfx_cue=b["sfx"],
                    duration_sec=7.0,
                )
                for i, b in enumerate(sw_ep["beats"], start=1)
            ]
            yt_title, yt_description, yt_hashtags, pinned_comment = build_secret_wars_metadata(sw_ep)
            script = GeneratedScript(
                category="mystery",
                topic_seed=f"{adapted['series_label']} Ep {episode_number}/{max_ep}",
                title=yt_title[:95],
                hook=sw_ep["hook"],
                scenes=scenes,
                description=yt_description,
                hashtags=yt_hashtags,
                thumbnail_concept=f"2D graphic-novel thumbnail for {sw_ep['title']}",
                fiction_disclaimer=(
                    "Original Hindi commentary & prediction using stylized original 2D art by DramaUnwind Studio."
                ),
                provider_used=f"{prefix}_ep_{episode_number:03d}",
            )
            c_hash = script.content_hash()
            if not self.db.story_hash_exists(c_hash):
                story_id = self.db.save_story(
                    "mystery",
                    script.topic_seed,
                    script.title,
                    script.hook,
                    c_hash,
                    script.to_dict(),
                    script.provider_used,
                )
            else:
                existing = [r for r in self.db.list_recent_stories(limit=120) if r["content_hash"] == c_hash]
                story_id = existing[0]["id"] if existing else None
            if story_id:
                self.db.update_job(job_id, story_id=story_id)
            (work_dir / "script.json").write_text(json.dumps(script.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")

            # Stage 2: Native Flow AI Hindi narration OR TTS fallback
            self.db.update_job(job_id, current_stage="voicing")
            ffmpeg_exe = resolve_ffmpeg_exe()
            vo_res, timings, total_dur = VoiceoverGenerator(self.settings, self.db, ffmpeg_exe).synthesize_episode_dialogue(
                adapted, work_dir  # type: ignore[arg-type]
            )
            is_flow_native = vo_res.provider_used == "flow_native_audio"
            self.db.update_job(job_id, voice_path=str(vo_res.audio_path))

            # Stage 3: Millisecond-synced Hindi captions
            self.db.update_job(job_id, current_stage="subtitling")
            sub_paths = write_episode_subtitles(adapted, timings, total_dur, work_dir / "subtitles")  # type: ignore[arg-type]
            self.db.update_job(job_id, subtitle_path=str(sub_paths["srt"]))

            # Stage 4: Flow AI clips OR copyright-safe AI Horde/HF comic panels + motion
            self.db.update_job(job_id, current_stage="visualizing")
            raw_visual_mp4 = render_episode_visuals(
                adapted,  # type: ignore[arg-type]
                timings,
                total_dur,
                work_dir / "visual_comic.mp4",
                settings=self.settings,
                db=self.db,
                voiceover_wav=vo_res.audio_path,
                native_flow_audio=is_flow_native,
            )
            hero_img = next(work_dir.glob("scene_*_horde.webp"), None) or next(work_dir.glob("scene_*_hf.png"), None)
            thumb_path = render_episode_thumbnail(adapted, work_dir / "thumbnail.png", hero_image=hero_img)  # type: ignore[arg-type]

            # Stage 5 & 6: Final render + QC
            final_mp4 = work_dir / f"{job_uid}_final.mp4"
            self.db.update_job(job_id, current_stage="rendering")
            render_meta = render_sharma_niwas_episode(
                episode=adapted,  # type: ignore[arg-type]
                timings=timings,
                total_duration_sec=total_dur,
                visual_mp4=raw_visual_mp4,
                voiceover_wav=vo_res.audio_path,
                subtitle_ass=sub_paths["ass"],
                out_mp4=final_mp4,
                work_dir=work_dir,
                native_flow_audio=is_flow_native,
            )
            self.db.update_job(job_id, current_stage="qc_checking", video_path=str(final_mp4))
            qc = run_quality_checks(
                video_path=final_mp4,
                subtitle_srt=sub_paths["srt"],
                script=script,
                music_asset_id=render_meta["music_license"]["asset_id"],
                min_duration_sec=30.0,
                max_duration_sec=60.0,
            )
            self.db.update_job(job_id, qc_report_json=json.dumps(qc.to_dict()))
            if not qc.passed:
                raise RuntimeError("Quality Control rejected Secret Wars episode: " + ", ".join(qc.failures))

            # Stage 7: YouTube upload
            uploader = YouTubeUploader(self.settings, self.db)
            if not allow_upload or not uploader.is_authorized():
                self.db.update_job(job_id, status="ready_for_upload", current_stage="ready_for_upload")
                return self.db.get_job(job_id) or {}

            self.db.update_job(job_id, current_stage="uploading")
            upload_hash = compute_upload_hash(final_mp4, script.title)
            up_res = uploader.upload_video(
                video_path=final_mp4,
                title=script.title,
                description=f"{script.description}\n\n{' '.join(script.hashtags)}",
                tags=script.hashtags,
                category="mystery",
                publish_at_utc_iso=scheduled_publish_at_utc,
                thumbnail_path=thumb_path if thumb_path.exists() else None,
            )
            self.db.update_job(
                job_id,
                status="completed",
                current_stage="scheduled_public",
                youtube_video_id=up_res.video_id,
                youtube_url=up_res.video_url,
                upload_hash=upload_hash,
            )
            if episode_number <= max_ep and episode_number >= int(self.db.get_setting(next_ep_key, 1)):
                self.db.set_setting(next_ep_key, min(max_ep + 1, episode_number + 1))
            self.db.log_event(
                "INFO",
                "notifier",
                f"Secret Wars Scheduled: {sw_ep['title']} -> {up_res.video_url}",
                {"series": series, "pinned_comment": pinned_comment},
            )
            if self.settings.notify_webhook_url:
                self._notify(f"{adapted['series_label']} Scheduled", f"{sw_ep['title']} -> {up_res.video_url}")
            return self.db.get_job(job_id) or {}

        except Exception as exc:
            self.db.update_job(job_id, status="failed", retry_count=1, error_message=str(exc))
            self.db.log_event("ERROR", "pipeline", f"{adapted['series_label']} Ep {episode_number} failed", {"error": str(exc)})
            self._notify("Pipeline Failed", f"{adapted['series_label']} Ep {episode_number}: {exc}")
            return self.db.get_job(job_id) or {}
