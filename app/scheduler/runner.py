"""Zero-cost scheduler supporting IST calendars, crash recovery, and GitHub state export."""

from __future__ import annotations

import argparse
import json
import threading
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app import CHANNEL_NAME, CHANNEL_TAGLINE, CHANNEL_URL
from app.config import Settings
from app.db import Database
from app.pipeline.orchestrator import PipelineOrchestrator
from app.youtube.uploader import YouTubeUploader


WEEKDAY_INDEX = {
    "Monday": 0,
    "Tuesday": 1,
    "Wednesday": 2,
    "Thursday": 3,
    "Friday": 4,
    "Saturday": 5,
    "Sunday": 6,
}


def _resolve_tz(tz_name: str) -> tzinfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        if tz_name in ("Asia/Kolkata", "IST"):
            return timezone(timedelta(hours=5, minutes=30), name="IST")
        return timezone.utc


def sync_repo_schedule_config(settings: Settings, db: Database) -> Dict[str, Any]:
    """Load editable root schedule_config.json into SQLite when present."""
    cfg_file = settings.root_dir / "schedule_config.json"
    if cfg_file.exists():
        loaded = json.loads(cfg_file.read_text(encoding="utf-8"))
        db.set_setting("schedule_config", loaded)
        return loaded
    return db.get_setting("schedule_config", {})


def export_public_state(settings: Settings, db: Database, out_path: Path) -> Path:
    """Write a non-secret JSON snapshot for the static GitHub Pages dashboard."""
    sched_cfg = db.get_setting("schedule_config", {})
    upcoming = compute_next_publish_slots(sched_cfg, tz_name=settings.youtube_default_timezone)
    yt_status = YouTubeUploader(settings, db).get_channel_status()
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "channel": {"name": CHANNEL_NAME, "tagline": CHANNEL_TAGLINE, "url": CHANNEL_URL},
        "config": settings.public_summary(),
        "youtube": yt_status,
        "schedule": sched_cfg,
        "upcoming_calendar": upcoming,
        "jobs": db.list_jobs(limit=30),
        "usage": db.get_today_usage(),
        "analytics": db.get_latest_analytics(),
        "logs": db.list_logs(limit=40),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return out_path


def compute_next_publish_slots(
    schedule_config: Dict[str, Any],
    now_utc: Optional[datetime] = None,
    tz_name: str = "Asia/Kolkata",
) -> List[Dict[str, str]]:
    """Compute upcoming UTC publish timestamps from configurable IST weekly slots."""
    tz = _resolve_tz(tz_name)
    now_local = (now_utc or datetime.now(timezone.utc)).astimezone(tz)
    slots = schedule_config.get("weekly_slots", [])
    upcoming: List[Dict[str, str]] = []

    for slot in slots:
        day_name = slot.get("day", "Monday")
        target_wd = WEEKDAY_INDEX.get(day_name, 0)
        hh, mm = [int(x) for x in slot.get("time_ist", "19:00").split(":")]
        days_ahead = (target_wd - now_local.weekday()) % 7
        candidate_local = now_local.replace(hour=hh, minute=mm, second=0, microsecond=0) + timedelta(days=days_ahead)
        if candidate_local <= now_local:
            candidate_local += timedelta(days=7)
        upcoming.append(
            {
                "day": day_name,
                "category": slot.get("category", "mythology"),
                "series": slot.get("series", ""),
                "publish_at_ist": candidate_local.isoformat(),
                "publish_at_utc": candidate_local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        )

    upcoming.sort(key=lambda item: item["publish_at_utc"])
    weekly_target = int(schedule_config.get("weekly_target", len(upcoming)))
    return upcoming[: max(1, weekly_target)]


def select_next_open_slot(
    slots: List[Dict[str, str]],
    existing_jobs: List[Dict[str, Any]],
    preferred_category: Optional[str] = None,
) -> Optional[Dict[str, str]]:
    """Pick the earliest upcoming slot not already assigned to an active/completed job."""
    active_statuses = {"completed", "ready_for_upload", "in_progress", "queued"}
    taken_timestamps = {
        j.get("scheduled_publish_at")
        for j in existing_jobs
        if j.get("status") in active_statuses and j.get("scheduled_publish_at")
    }
    ordered = (
        [s for s in slots if s.get("category") == preferred_category]
        + [s for s in slots if s.get("category") != preferred_category]
        if preferred_category
        else slots
    )
    for candidate in ordered:
        if candidate["publish_at_utc"] not in taken_timestamps:
            return candidate
    return None


class AutomationScheduler:
    """Runs resumable production jobs on local hosts or GitHub Actions runners."""

    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db
        self.orchestrator = PipelineOrchestrator(settings, db)
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def _missing_flow_clips_for_series(self, series_name: str, ep_num: int) -> List[int]:
        from app.providers.sharma_niwas_renderer import find_episode_flow_clip

        if series_name == "sharma_niwas":
            from app.data import get_episode

            episode_spec: Dict[str, Any] = get_episode(ep_num)  # type: ignore[assignment]
        else:
            from app.data.secret_wars import get_secret_wars_episode
            from app.data.secret_wars.adapter import to_episode_adapter

            episode_spec = to_episode_adapter(get_secret_wars_episode(series_name, ep_num))  # type: ignore[arg-type]

        return [
            idx
            for idx in range(1, len(episode_spec["beats"]) + 1)
            if find_episode_flow_clip(episode_spec, idx, self.settings.flow_clips_dir) is None  # type: ignore[arg-type]
        ]

    def _run_series_slot(
        self,
        series_name: str,
        slot: Dict[str, str],
        cfg: Dict[str, Any],
        allow_upload: bool,
    ) -> Dict[str, Any]:
        max_map = {
            "sharma_niwas": 100,
            "secret_wars_predictions": 15,
            "secret_wars_saga": 60,
        }
        clip_hint_map = {
            "sharma_niwas": "assets/flow_clips/ep{ep:03d}/",
            "secret_wars_predictions": "assets/flow_clips/sw_pred/ep{ep:03d}/",
            "secret_wars_saga": "assets/flow_clips/sw_saga/ep{ep:03d}/",
        }
        if series_name not in max_map:
            return {"series": series_name, "triggered_new": False, "reason": "unknown_series"}

        next_ep = int(self.db.get_setting(f"{series_name}_next_ep", 1))
        if next_ep > max_map[series_name]:
            return {
                "series": series_name,
                "triggered_new": False,
                "reason": f"{series_name}_completed",
            }

        req_map = cfg.get("series_require_flow", {})
        require_clips = bool(req_map.get(series_name, cfg.get("require_flow_clips", False)))
        if require_clips:
            missing_clips = self._missing_flow_clips_for_series(series_name, next_ep)
            if missing_clips:
                folder_hint = clip_hint_map[series_name].format(ep=next_ep)
                self.db.log_event(
                    "WARN",
                    "scheduler",
                    f"Skipped auto-run for {series_name} Ep {next_ep}: awaiting Flow AI clips in {folder_hint}",
                    {"series": series_name, "episode": next_ep, "missing_beats": missing_clips},
                )
                return {
                    "series": series_name,
                    "triggered_new": False,
                    "reason": "awaiting_flow_clips",
                    "episode": next_ep,
                }

        if series_name == "sharma_niwas":
            job = self.orchestrator.run_sharma_niwas_episode(
                episode_number=next_ep,
                scheduled_publish_at_utc=slot["publish_at_utc"],
                allow_upload=allow_upload,
            )
        else:
            job = self.orchestrator.run_secret_wars_episode(
                series=series_name,
                episode_number=next_ep,
                scheduled_publish_at_utc=slot["publish_at_utc"],
                allow_upload=allow_upload,
            )
        return {
            "series": series_name,
            "triggered_new": True,
            "episode": next_ep,
            "publish_at_utc": slot["publish_at_utc"],
            "job_uid": job.get("job_uid"),
            "status": job.get("status"),
        }

    def run_tick(self, allow_upload: bool = True, now_utc: Optional[datetime] = None) -> Dict[str, Any]:
        """Resume interrupted jobs and trigger due scheduled slot(s) for single- or multi-series mode."""
        resumed = self.orchestrator.resume_pending_jobs(allow_upload=allow_upload)
        cfg = self.db.get_setting("schedule_config", {})
        if not cfg.get("automation_enabled", False):
            return {"resumed": resumed, "triggered_new": False, "reason": "automation_paused"}

        ref_now = now_utc or datetime.now(timezone.utc)
        slots = compute_next_publish_slots(cfg, now_utc=ref_now, tz_name=self.settings.youtube_default_timezone)
        if not slots:
            return {"resumed": resumed, "triggered_new": False, "reason": "no_slots_configured"}

        existing = self.db.list_jobs(limit=60)
        # Multi-series mode: each slot carries its own "series" and runs independently within a 22h window
        if any(s.get("series") for s in slots):
            active_statuses = {"completed", "ready_for_upload", "in_progress", "queued"}
            taken = {
                j.get("scheduled_publish_at")
                for j in existing
                if j.get("status") in active_statuses and j.get("scheduled_publish_at")
            }
            cutoff_utc = ref_now + timedelta(hours=22)
            seen_series: set[str] = set()
            results: List[Dict[str, Any]] = []
            for slot in slots:
                s_name = slot.get("series") or cfg.get("series_mode", "sharma_niwas")
                if s_name in seen_series:
                    continue
                seen_series.add(s_name)
                if slot["publish_at_utc"] in taken:
                    results.append({
                        "series": s_name,
                        "triggered_new": False,
                        "reason": "next_slot_already_prepared",
                        "publish_at_utc": slot["publish_at_utc"],
                    })
                    continue
                slot_dt = datetime.fromisoformat(slot["publish_at_utc"].replace("Z", "+00:00"))
                if slot_dt > cutoff_utc:
                    results.append({
                        "series": s_name,
                        "triggered_new": False,
                        "reason": "slot_outside_22h_window",
                        "publish_at_utc": slot["publish_at_utc"],
                    })
                    continue
                results.append(self._run_series_slot(s_name, slot, cfg, allow_upload))
            any_triggered = any(r.get("triggered_new") for r in results)
            return {
                "resumed": resumed,
                "triggered_new": any_triggered,
                "mode": "multi_series",
                "results": results,
            }

        # Pick the earliest upcoming slot that does not yet have a completed/ready job (legacy single-series mode)
        next_slot = select_next_open_slot(slots, existing)

        if next_slot is None:
            return {"resumed": resumed, "triggered_new": False, "reason": "all_upcoming_slots_prepared"}
        if int(cfg.get("weekly_target", len(slots))) <= 7 and next_slot != slots[0]:
            # In 1-video/day mode, backup crons must not pre-fill future days once today's slot is prepared
            return {"resumed": resumed, "triggered_new": False, "reason": "next_slot_already_prepared"}

        if cfg.get("series_mode") == "sharma_niwas":
            out = self._run_series_slot("sharma_niwas", next_slot, cfg, allow_upload)
            out["resumed"] = resumed
            return out

        job = self.orchestrator.create_and_run_job(
            category=next_slot["category"],
            scheduled_publish_at_utc=next_slot["publish_at_utc"],
            allow_upload=allow_upload,
        )
        return {"resumed": resumed, "triggered_new": True, "job_uid": job.get("job_uid"), "status": job.get("status")}

    def start_background(self, interval_sec: int = 300) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()

        def _loop() -> None:
            while not self._stop_event.is_set():
                try:
                    self.run_tick()
                except Exception as exc:
                    self.db.log_event("ERROR", "scheduler", "Scheduler loop error", {"error": str(exc)})
                self._stop_event.wait(interval_sec)

        self._thread = threading.Thread(target=_loop, name="du-scheduler", daemon=True)
        self._thread.start()

    def stop_background(self) -> None:
        self._stop_event.set()


def main() -> None:
    parser = argparse.ArgumentParser(description="DramaUnwind Studio Scheduler CLI")
    parser.add_argument("--once", action="store_true", help="Run one scheduled tick.")
    parser.add_argument("--episode", type=int, default=0, help="Run a specific episode number.")
    parser.add_argument(
        "--series",
        choices=("sharma_niwas", "secret_wars_predictions", "secret_wars_saga"),
        default="sharma_niwas",
        help="Target series when running --episode.",
    )
    parser.add_argument("--category", choices=("mythology", "mystery", "comedy", "science"), help="Force-run a specific category.")
    parser.add_argument("--topic", default=None, help="Optional topic seed for manual run.")
    parser.add_argument("--publish-at", default="", help="Optional UTC ISO publish timestamp override (YYYY-MM-DDTHH:MM:SSZ).")
    parser.add_argument("--no-upload", action="store_true", help="Produce & QC without uploading to YouTube.")
    parser.add_argument("--sync-schedule", action="store_true", help="Sync root schedule_config.json into SQLite.")
    parser.add_argument("--sync-analytics", action="store_true", help="Sync YouTube analytics if authorized.")
    parser.add_argument("--export-state", default="", help="Export non-secret JSON snapshot for GitHub Pages.")
    args = parser.parse_args()

    settings = Settings.from_env()
    db = Database(settings.db_path)
    if args.sync_schedule:
        sync_repo_schedule_config(settings, db)

    allow_upload = not args.no_upload
    if args.sync_analytics:
        try:
            YouTubeUploader(settings, db).sync_analytics()
        except Exception as exc:
            db.log_event("WARN", "analytics", "Analytics sync skipped", {"error": str(exc)})

    scheduler = AutomationScheduler(settings, db)

    if args.episode > 0:
        cfg = db.get_setting("schedule_config", {})
        slots = compute_next_publish_slots(cfg, tz_name=settings.youtube_default_timezone)
        target_slots = [s for s in slots if not s.get("series") or s.get("series") == args.series] or slots
        open_slot = select_next_open_slot(target_slots, db.list_jobs(limit=60))
        fallback_utc = target_slots[0]["publish_at_utc"] if target_slots else "2099-01-01T14:45:00Z"
        pub_utc = args.publish_at.strip() or (open_slot["publish_at_utc"] if open_slot else fallback_utc)
        if args.series == "sharma_niwas":
            result = scheduler.orchestrator.run_sharma_niwas_episode(
                episode_number=args.episode,
                scheduled_publish_at_utc=pub_utc,
                allow_upload=allow_upload,
            )
        else:
            result = scheduler.orchestrator.run_secret_wars_episode(
                series=args.series,
                episode_number=args.episode,
                scheduled_publish_at_utc=pub_utc,
                allow_upload=allow_upload,
            )
        print(json.dumps({"series": args.series, "manual_episode": args.episode, "job_uid": result.get("job_uid"), "status": result.get("status")}))
    elif args.category:
        cfg = db.get_setting("schedule_config", {})
        slots = compute_next_publish_slots(cfg, tz_name=settings.youtube_default_timezone)
        open_slot = select_next_open_slot(slots, db.list_jobs(limit=60), preferred_category=args.category)
        fallback_utc = slots[0]["publish_at_utc"] if slots else "2099-01-01T14:45:00Z"
        pub_utc = args.publish_at.strip() or (open_slot["publish_at_utc"] if open_slot else fallback_utc)
        result = scheduler.orchestrator.create_and_run_job(
            category=args.category,
            scheduled_publish_at_utc=pub_utc,
            topic_seed=args.topic,
            allow_upload=allow_upload,
        )
        print(json.dumps({"manual_run": True, "job_uid": result.get("job_uid"), "status": result.get("status")}))
    elif args.once:
        print(json.dumps(scheduler.run_tick(allow_upload=allow_upload)))

    if args.export_state:
        export_public_state(settings, db, Path(args.export_state))


if __name__ == "__main__":
    main()
