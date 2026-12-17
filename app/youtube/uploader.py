"""Official YouTube Data API v3 OAuth uploader with duplicate prevention and scheduled publishing."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from app.config import Settings
from app.db import Database


YOUTUBE_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]

CATEGORY_TO_YOUTUBE_ID: Dict[str, str] = {
    "mythology": "24",  # Entertainment
    "mystery": "24",    # Entertainment
    "comedy": "23",     # Comedy
    "science": "28",    # Science & Technology
}


@dataclass
class UploadResult:
    video_id: str
    video_url: str
    privacy_status: str
    publish_at: str
    thumbnail_uploaded: bool
    warning: str = ""


def compute_upload_hash(video_path: Path, title: str) -> str:
    h = hashlib.sha256()
    h.update(title.strip().lower().encode("utf-8"))
    with video_path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


class YouTubeUploader:
    """Manages official OAuth2 authorization, resumable uploads, and channel stats."""

    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db

    def _google_libs_available(self) -> bool:
        for mod in ("googleapiclient", "google_auth_oauthlib", "google.oauth2"):
            try:
                if importlib.util.find_spec(mod) is None:
                    return False
            except ModuleNotFoundError:
                return False
        return True

    def is_authorized(self) -> bool:
        return bool(self.settings.youtube_token_json.strip() or self.settings.youtube_token_file.exists())

    def authorize_interactive(self) -> Dict[str, Any]:
        """Run official browser-based OAuth2 flow (never asks for password or OTP)."""
        if not self._google_libs_available():
            raise RuntimeError("Google API client packages are not installed. Run pip install -r requirements.txt.")
        if not self.settings.youtube_client_secrets_file.exists():
            raise FileNotFoundError(
                f"Missing OAuth client secrets file at {self.settings.youtube_client_secrets_file}. "
                "Download Desktop App OAuth JSON from Google Cloud Console."
            )

        from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore

        flow = InstalledAppFlow.from_client_secrets_file(
            str(self.settings.youtube_client_secrets_file), YOUTUBE_SCOPES
        )
        creds = flow.run_local_server(port=0)
        self.settings.youtube_token_file.parent.mkdir(parents=True, exist_ok=True)
        self.settings.youtube_token_file.write_text(creds.to_json(), encoding="utf-8")
        self.db.log_event("INFO", "youtube_oauth", "YouTube channel authorized via OAuth2.")
        return self.get_channel_status()

    def disconnect(self) -> None:
        if self.settings.youtube_token_file.exists():
            self.settings.youtube_token_file.unlink()
        self.db.log_event("INFO", "youtube_oauth", "YouTube OAuth token removed (disconnected).")

    def _build_service(self) -> Any:
        if not self._google_libs_available():
            raise RuntimeError("Google API client libraries are not installed.")
        if not self.is_authorized():
            raise PermissionError("YouTube channel is not authorized yet. Connect via Dashboard OAuth or YOUTUBE_TOKEN_JSON.")

        from google.auth.transport.requests import Request  # type: ignore
        from google.oauth2.credentials import Credentials  # type: ignore
        from googleapiclient.discovery import build  # type: ignore

        if self.settings.youtube_token_json.strip():
            token_info = json.loads(self.settings.youtube_token_json)
            creds = Credentials.from_authorized_user_info(token_info, YOUTUBE_SCOPES)
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
        else:
            creds = Credentials.from_authorized_user_file(str(self.settings.youtube_token_file), YOUTUBE_SCOPES)
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
                self.settings.youtube_token_file.write_text(creds.to_json(), encoding="utf-8")
        return build("youtube", "v3", credentials=creds)

    def get_channel_status(self) -> Dict[str, Any]:
        base = {
            "channel_handle": self.settings.youtube_channel_handle,
            "secrets_present": bool(
                self.settings.youtube_client_secrets_json.strip() or self.settings.youtube_client_secrets_file.exists()
            ),
            "authorized": self.is_authorized(),
            "libs_installed": self._google_libs_available(),
            "channel_title": None,
            "channel_id": None,
            "subscribers": None,
            "views": None,
            "verification_note": (
                "Unverified Google Cloud OAuth apps upload videos as private until YouTube API audit approval."
            ),
        }
        if not self.is_authorized() or not self._google_libs_available():
            return base
        try:
            yt = self._build_service()
            resp = yt.channels().list(part="snippet,statistics", mine=True).execute()
            items = resp.get("items", [])
            if items:
                item = items[0]
                stats = item.get("statistics", {})
                base["channel_id"] = item.get("id")
                base["channel_title"] = item.get("snippet", {}).get("title")
                base["subscribers"] = int(stats.get("subscriberCount", 0))
                base["views"] = int(stats.get("viewCount", 0))
        except Exception as exc:
            base["error"] = str(exc)
        return base

    def upload_video(
        self,
        video_path: Path,
        title: str,
        description: str,
        tags: List[str],
        category: str,
        publish_at_utc_iso: Optional[str] = None,
        thumbnail_path: Optional[Path] = None,
        progress_cb: Optional[Callable[[int], None]] = None,
    ) -> UploadResult:
        if not video_path.exists():
            raise FileNotFoundError(f"Video file missing: {video_path}")

        upload_hash = compute_upload_hash(video_path, title)
        if self.db.upload_hash_exists(upload_hash):
            raise RuntimeError("Duplicate upload blocked: identical video/title hash was already uploaded.")

        # Quota guard: YouTube Data API v3 free tier = 10,000 units/day; videos.insert costs ~1600 units
        if not self.db.check_and_increment_quota("youtube_upload", 5):
            raise RuntimeError("Daily YouTube upload safety cap (5 videos/day) reached to protect free API quota.")

        from googleapiclient.errors import HttpError  # type: ignore
        from googleapiclient.http import MediaFileUpload  # type: ignore

        yt = self._build_service()
        status_block: Dict[str, Any] = {
            "privacyStatus": "private",
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": True,
        }
        if publish_at_utc_iso and self.settings.youtube_upload_as_private_scheduled:
            status_block["publishAt"] = publish_at_utc_iso

        body = {
            "snippet": {
                "title": title[:100],
                "description": description[:5000],
                "tags": [t.lstrip("#") for t in tags[:15]],
                "categoryId": CATEGORY_TO_YOUTUBE_ID.get(category, "24"),
                "defaultLanguage": "hi",
                "defaultAudioLanguage": "hi",
            },
            "status": status_block,
        }

        media = MediaFileUpload(str(video_path), chunksize=4 * 1024 * 1024, resumable=True, mimetype="video/mp4")
        request = yt.videos().insert(part="snippet,status", body=body, media_body=media)

        response = None
        retries = 0
        synthetic_fallback_used = False
        while response is None:
            try:
                status, response = request.next_chunk()
                if status and progress_cb:
                    progress_cb(int(status.progress() * 100))
            except HttpError as exc:
                err_status = getattr(getattr(exc, "resp", None), "status", None)
                raw_content = getattr(exc, "content", b"")
                err_content = (
                    raw_content.decode("utf-8", errors="ignore")
                    if isinstance(raw_content, bytes)
                    else str(raw_content)
                )
                err_detail = f"{exc} {err_content}"
                if (
                    not synthetic_fallback_used
                    and err_status == 400
                    and "containsSyntheticMedia" in err_detail
                    and "containsSyntheticMedia" in status_block
                ):
                    synthetic_fallback_used = True
                    status_block.pop("containsSyntheticMedia", None)
                    self.db.log_event(
                        "WARN",
                        "youtube_upload",
                        "YouTube rejected containsSyntheticMedia (HTTP 400); retrying upload without it.",
                        {"error": str(exc)},
                    )
                    media = MediaFileUpload(
                        str(video_path), chunksize=4 * 1024 * 1024, resumable=True, mimetype="video/mp4"
                    )
                    request = yt.videos().insert(part="snippet,status", body=body, media_body=media)
                    continue
                if err_status in (500, 502, 503, 504) and retries < 3:
                    retries += 1
                    time.sleep(2 ** retries)
                    continue
                raise

        video_id = response["id"]
        video_url = f"https://www.youtube.com/shorts/{video_id}"
        thumb_ok = False
        warning = ""

        if thumbnail_path and thumbnail_path.exists():
            try:
                yt.thumbnails().set(
                    videoId=video_id,
                    media_body=MediaFileUpload(str(thumbnail_path), mimetype="image/png"),
                ).execute()
                thumb_ok = True
            except Exception as exc:
                warning = f"Thumbnail skipped (channel phone verification may be required): {exc}"

        return UploadResult(
            video_id=video_id,
            video_url=video_url,
            privacy_status=status_block["privacyStatus"],
            publish_at=publish_at_utc_iso or "",
            thumbnail_uploaded=thumb_ok,
            warning=warning,
        )

    def sync_analytics(self) -> List[Dict[str, Any]]:
        """Pull latest view/like/comment counts and reconcile early-published scheduled videos."""
        if not self.is_authorized() or not self._google_libs_available():
            return []
        jobs = [j for j in self.db.list_jobs(limit=30) if j.get("youtube_video_id")]
        ids = [j["youtube_video_id"] for j in jobs if j.get("youtube_video_id")]
        if not ids:
            return []
        job_by_vid = {j["youtube_video_id"]: j for j in jobs if j.get("youtube_video_id")}
        yt = self._build_service()
        resp = yt.videos().list(part="statistics,status,snippet", id=",".join(ids[:40])).execute()
        now_utc = datetime.now(timezone.utc)
        results = []
        for item in resp.get("items", []):
            vid = item["id"]
            st = item.get("statistics", {})
            views = int(st.get("viewCount", 0))
            likes = int(st.get("likeCount", 0))
            comments = int(st.get("commentCount", 0))
            self.db.save_analytics_snapshot(vid, views, likes, comments)
            self._reconcile_early_publish(job_by_vid.get(vid), item, now_utc)
            results.append({"youtube_video_id": vid, "views": views, "likes": likes, "comments": comments})
        return results

    def _reconcile_early_publish(
        self,
        job: Optional[Dict[str, Any]],
        video_item: Dict[str, Any],
        now_utc: datetime,
    ) -> bool:
        """Free a future schedule slot if YouTube reports the video was manually published early."""
        if not job or not job.get("scheduled_publish_at"):
            return False
        status_info = video_item.get("status", {})
        if status_info.get("privacyStatus") != "public":
            return False
        try:
            sched_dt = datetime.fromisoformat(job["scheduled_publish_at"].replace("Z", "+00:00"))
        except ValueError:
            return False
        if sched_dt <= now_utc:
            return False
        raw_pub = video_item.get("snippet", {}).get("publishedAt")
        actual_pub = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        if raw_pub:
            try:
                actual_pub = datetime.fromisoformat(raw_pub.replace("Z", "+00:00")).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            except ValueError:
                pass
        self.db.update_job(job["id"], scheduled_publish_at=actual_pub, current_stage="published_public")
        self.db.log_event(
            "INFO",
            "analytics",
            f"Reconciled early-published video {video_item.get('id')} to {actual_pub}; freed scheduled slot",
            {"job_uid": job.get("job_uid"), "previous_scheduled_publish_at": job["scheduled_publish_at"]},
        )
        return True
