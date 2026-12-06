"""FastAPI backend serving the dark cinematic dashboard and real system state."""

from __future__ import annotations

import json
import os
import platform
import shutil
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import CHANNEL_NAME, CHANNEL_TAGLINE, CHANNEL_URL, __version__
from app.config import Settings
from app.db import Database
from app.pipeline.orchestrator import PipelineOrchestrator
from app.scheduler.runner import AutomationScheduler, compute_next_publish_slots
from app.youtube.uploader import YouTubeUploader, compute_upload_hash


settings = Settings.from_env()
settings.ensure_directories()
db = Database(settings.db_path)
scheduler = AutomationScheduler(settings, db)

app = FastAPI(title="DramaUnwind Studio Automation API", version=__version__)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8000", "http://localhost:8000"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def require_dashboard_auth(
    authorization: Optional[str] = Header(default=None),
    x_dashboard_token: Optional[str] = Header(default=None),
) -> None:
    expected = settings.dashboard_auth_token
    if not expected or expected == "change-me-to-a-long-random-secret":
        return
    token = x_dashboard_token or ""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if token != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing dashboard auth token.")


class RunJobRequest(BaseModel):
    category: str = Field(pattern="^(mythology|mystery|comedy|science)$")
    topic_seed: Optional[str] = None
    allow_upload: bool = True


class ToggleAutomationRequest(BaseModel):
    enabled: bool


class ScheduleUpdateRequest(BaseModel):
    publish_time_ist: str
    weekly_target: int = Field(ge=1, le=21)
    min_duration_sec: int = Field(ge=20, le=55)
    max_duration_sec: int = Field(ge=30, le=60)
    weekly_slots: List[Dict[str, str]]


@app.on_event("startup")
def on_startup() -> None:
    scheduler.start_background(interval_sec=300)


@app.on_event("shutdown")
def on_shutdown() -> None:
    scheduler.stop_background()


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {"status": "ok", "channel": CHANNEL_NAME, "version": __version__}


@app.get("/api/state", dependencies=[Depends(require_dashboard_auth)])
def get_state() -> Dict[str, Any]:
    sched_cfg = db.get_setting("schedule_config", {})
    upcoming = compute_next_publish_slots(sched_cfg, tz_name=settings.youtube_default_timezone)
    yt_status = YouTubeUploader(settings, db).get_channel_status()
    disk = shutil.disk_usage(settings.output_dir)
    return {
        "channel": {"name": CHANNEL_NAME, "tagline": CHANNEL_TAGLINE, "url": CHANNEL_URL},
        "hardware": {
            "os": platform.platform(),
            "cpu_cores": os.cpu_count(),
            "output_drive_free_gb": round(disk.free / (1024 ** 3), 2),
        },
        "config": settings.public_summary(),
        "youtube": yt_status,
        "schedule": sched_cfg,
        "upcoming_calendar": upcoming,
        "jobs": db.list_jobs(limit=40),
        "stories": db.list_recent_stories(limit=25),
        "usage": db.get_today_usage(),
        "analytics": db.get_latest_analytics(),
        "logs": db.list_logs(limit=60),
    }


@app.post("/api/automation/toggle", dependencies=[Depends(require_dashboard_auth)])
def toggle_automation(payload: ToggleAutomationRequest) -> Dict[str, Any]:
    cfg = db.get_setting("schedule_config", {})
    cfg["automation_enabled"] = payload.enabled
    db.set_setting("schedule_config", cfg)
    db.log_event("INFO", "automation", f"Automation {'started' if payload.enabled else 'stopped'} from dashboard.")
    return {"automation_enabled": payload.enabled}


@app.put("/api/schedule", dependencies=[Depends(require_dashboard_auth)])
def update_schedule(payload: ScheduleUpdateRequest) -> Dict[str, Any]:
    cfg = db.get_setting("schedule_config", {})
    cfg.update(payload.model_dump())
    db.set_setting("schedule_config", cfg)
    db.log_event("INFO", "schedule", "Schedule configuration updated.", cfg)
    return cfg


@app.post("/api/jobs/run-now", dependencies=[Depends(require_dashboard_auth)])
def run_job_now(payload: RunJobRequest) -> Dict[str, Any]:
    cfg = db.get_setting("schedule_config", {})
    upcoming = compute_next_publish_slots(cfg, tz_name=settings.youtube_default_timezone)
    matching = next((s for s in upcoming if s["category"] == payload.category), upcoming[0] if upcoming else None)
    publish_at = matching["publish_at_utc"] if matching else "2099-01-01T13:30:00Z"

    orch = PipelineOrchestrator(settings, db)
    thread = threading.Thread(
        target=orch.create_and_run_job,
        kwargs={
            "category": payload.category,
            "scheduled_publish_at_utc": publish_at,
            "topic_seed": payload.topic_seed,
            "allow_upload": payload.allow_upload,
        },
        daemon=True,
    )
    thread.start()
    return {"queued": True, "category": payload.category, "publish_at_utc": publish_at}


@app.post("/api/jobs/{job_id}/retry", dependencies=[Depends(require_dashboard_auth)])
def retry_job(job_id: int) -> Dict[str, Any]:
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    orch = PipelineOrchestrator(settings, db)
    threading.Thread(target=orch.run_job, args=(job_id,), daemon=True).start()
    return {"retrying": True, "job_id": job_id}


@app.post("/api/jobs/{job_id}/upload", dependencies=[Depends(require_dashboard_auth)])
def manual_upload(job_id: int) -> Dict[str, Any]:
    job = db.get_job(job_id)
    if not job or not job.get("video_path"):
        raise HTTPException(status_code=404, detail="Rendered video not found for job.")
    story_rows = [r for r in db.list_recent_stories(limit=200) if r["id"] == job.get("story_id")]
    if not story_rows:
        raise HTTPException(status_code=404, detail="Story metadata not found.")
    script = json.loads(story_rows[0]["script_json"])
    video_path = Path(job["video_path"])
    thumb_path = video_path.parent / "thumbnail.png"
    uploader = YouTubeUploader(settings, db)
    res = uploader.upload_video(
        video_path=video_path,
        title=script["title"],
        description=f"{script['description']}\n\n{' '.join(script['hashtags'])}",
        tags=script["hashtags"],
        category=job["category"],
        publish_at_utc_iso=job["scheduled_publish_at"],
        thumbnail_path=thumb_path if thumb_path.exists() else None,
    )
    db.update_job(
        job_id,
        status="completed",
        current_stage="scheduled_public",
        youtube_video_id=res.video_id,
        youtube_url=res.video_url,
        upload_hash=compute_upload_hash(video_path, script["title"]),
    )
    return {"uploaded": True, "video_id": res.video_id, "video_url": res.video_url}


@app.post("/api/youtube/authorize", dependencies=[Depends(require_dashboard_auth)])
def youtube_authorize() -> Dict[str, Any]:
    try:
        return YouTubeUploader(settings, db).authorize_interactive()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/youtube/disconnect", dependencies=[Depends(require_dashboard_auth)])
def youtube_disconnect() -> Dict[str, Any]:
    YouTubeUploader(settings, db).disconnect()
    return {"disconnected": True}


@app.post("/api/analytics/sync", dependencies=[Depends(require_dashboard_auth)])
def analytics_sync() -> Dict[str, Any]:
    data = YouTubeUploader(settings, db).sync_analytics()
    return {"synced": len(data), "items": data}


@app.get("/api/media/{job_uid}/{asset_name}", dependencies=[Depends(require_dashboard_auth)])
def serve_job_media(job_uid: str, asset_name: str) -> FileResponse:
    allowed = {
        "video": f"{job_uid}_final.mp4",
        "voice": "voiceover.wav",
        "thumbnail": "thumbnail.png",
        "script": "script.json",
    }
    if asset_name not in allowed:
        raise HTTPException(status_code=400, detail="Unsupported asset type.")
    target = (settings.output_dir / job_uid / allowed[asset_name]).resolve()
    if not str(target).startswith(str(settings.output_dir.resolve())) or not target.exists():
        raise HTTPException(status_code=404, detail="Media asset not found.")
    return FileResponse(target)


dashboard_dir = Path(__file__).resolve().parent.parent / "dashboard"
if dashboard_dir.exists():
    app.mount("/", StaticFiles(directory=str(dashboard_dir), html=True), name="dashboard")
