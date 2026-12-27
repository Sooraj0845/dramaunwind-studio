"""Resumable YouTube Data API v3 uploader for Secret Wars episodes.

Supports BOTH credential styles:
1. Standalone secrets: YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN
2. Existing DramaUnwind Studio secrets: YOUTUBE_TOKEN_JSON (and optional YOUTUBE_CLIENT_SECRETS_JSON)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Tuple

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
EPISODES_DIR = ROOT / "episodes"
OUTPUT_DIR = ROOT / "output"
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def load_oauth_credentials() -> Tuple[str, str, str]:
    client_id = os.getenv("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.getenv("YOUTUBE_CLIENT_SECRET", "").strip()
    refresh_token = os.getenv("YOUTUBE_REFRESH_TOKEN", "").strip()
    if client_id and client_secret and refresh_token:
        return client_id, client_secret, refresh_token

    token_json_raw = os.getenv("YOUTUBE_TOKEN_JSON", "").strip()
    if token_json_raw:
        token_data = json.loads(token_json_raw)
        client_id = client_id or str(token_data.get("client_id", "")).strip()
        client_secret = client_secret or str(token_data.get("client_secret", "")).strip()
        refresh_token = refresh_token or str(token_data.get("refresh_token", "")).strip()

    secrets_json_raw = os.getenv("YOUTUBE_CLIENT_SECRETS_JSON", "").strip()
    if secrets_json_raw and (not client_id or not client_secret):
        s_data = json.loads(secrets_json_raw)
        cfg = s_data.get("installed") or s_data.get("web") or {}
        client_id = client_id or str(cfg.get("client_id", "")).strip()
        client_secret = client_secret or str(cfg.get("client_secret", "")).strip()

    missing: List[str] = []
    if not client_id:
        missing.append("YOUTUBE_CLIENT_ID")
    if not client_secret:
        missing.append("YOUTUBE_CLIENT_SECRET")
    if not refresh_token:
        missing.append("YOUTUBE_REFRESH_TOKEN")
    if missing:
        raise RuntimeError(
            "Missing YouTube OAuth environment variables: "
            + ", ".join(missing)
            + ". Run scripts/get_refresh_token.py locally and add them to GitHub Secrets "
            "(or provide YOUTUBE_TOKEN_JSON)."
        )
    return client_id, client_secret, refresh_token


def build_tags(raw_tags: List[str]) -> List[str]:
    cleaned: List[str] = []
    total_chars = 0
    for tag in raw_tags:
        t = str(tag).strip().lstrip("#")
        if not t or t in cleaned:
            continue
        add_len = len(t) + (1 if cleaned else 0)
        if total_chars + add_len > 480:
            break
        cleaned.append(t)
        total_chars += add_len
    return cleaned


def upload_video_file(
    mp4_path: Path,
    title: str,
    description: str,
    tags: List[str],
    category_id: str = "24",
    lang: str = "hi",
    thumb_path: Path | None = None,
    publish_at: str = "",
) -> Dict[str, str]:
    load_dotenv()
    if not mp4_path.exists():
        raise FileNotFoundError(f"Video file not found: {mp4_path}")

    client_id, client_secret, refresh_token = load_oauth_credentials()
    privacy_status = os.getenv("YOUTUBE_PRIVACY_STATUS", "private").strip().lower()
    if privacy_status not in ("private", "unlisted", "public"):
        privacy_status = "private"
    # YouTube requires privacyStatus='private' when scheduling publishAt.
    publish_at_clean = publish_at.strip()
    if publish_at_clean:
        privacy_status = "private"

    from google.auth.transport.requests import Request  # type: ignore
    from google.oauth2.credentials import Credentials  # type: ignore
    from googleapiclient.discovery import build  # type: ignore
    from googleapiclient.errors import HttpError  # type: ignore
    from googleapiclient.http import MediaFileUpload  # type: ignore

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=SCOPES,
    )
    creds.refresh(Request())
    youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)

    safe_title = str(title).strip()[:100]
    safe_desc = str(description)[:4950]
    safe_tags = build_tags(tags)

    status_body: Dict[str, object] = {
        "privacyStatus": privacy_status,
        "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": True,
    }
    if publish_at_clean:
        status_body["publishAt"] = publish_at_clean

    body = {
        "snippet": {
            "title": safe_title,
            "description": safe_desc,
            "tags": safe_tags,
            "categoryId": str(category_id or "24"),
            "defaultAudioLanguage": lang,
            "defaultLanguage": lang,
        },
        "status": status_body,
    }

    media = MediaFileUpload(str(mp4_path), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    sched_note = f", publishAt={publish_at_clean}" if publish_at_clean else ""
    print(f"Uploading {mp4_path.name} ({privacy_status}{sched_note}) -> '{safe_title}' ...")
    response = None
    try:
        while response is None:
            status, response = request.next_chunk()
            if status:
                print(f"  Upload progress: {int(status.progress() * 100)}%")
    except HttpError as err:
        if "containsSyntheticMedia" in str(err):
            print("[WARN] API rejected containsSyntheticMedia field; retrying without it...")
            body["status"].pop("containsSyntheticMedia", None)
            request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
            while response is None:
                status, response = request.next_chunk()
        else:
            raise

    video_id = response["id"]
    url = f"https://youtu.be/{video_id}"
    print(f"UPLOAD COMPLETE: {url} (id={video_id}, privacy={privacy_status}{sched_note})")

    if thumb_path and thumb_path.exists():
        try:
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(str(thumb_path), mimetype="image/jpeg", resumable=False),
            ).execute()
            print(f"THUMBNAIL ATTACHED: {thumb_path.name}")
        except Exception as thumb_exc:
            print(f"[WARN] Could not attach custom thumbnail ({thumb_exc}); upload itself succeeded.")

    return {"video_id": video_id, "url": url, "privacy_status": privacy_status}


def upload_episode(episode_id: str, publish_at: str = "") -> Dict[str, str]:
    ep_path = EPISODES_DIR / f"{episode_id}.json"
    if not ep_path.exists():
        ep_path = Path(episode_id)
    episode = json.loads(ep_path.read_text(encoding="utf-8"))
    ep_id = str(episode["id"])
    mp4_path = OUTPUT_DIR / f"{ep_id}.mp4"
    thumb_path = OUTPUT_DIR / f"{ep_id}_thumb.jpg"
    lang = "hi" if str(episode.get("voice", "")).startswith("hi-") else "en"
    return upload_video_file(
        mp4_path=mp4_path,
        title=str(episode["title"]),
        description=str(episode.get("description", "")),
        tags=list(episode.get("tags", [])),
        category_id=str(episode.get("category_id", "24")),
        lang=lang,
        thumb_path=thumb_path if thumb_path.exists() else None,
        publish_at=publish_at,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload rendered episode or full-movie MP4 to YouTube via Data API v3.")
    parser.add_argument("--episode", default="", help="Episode ID under episodes/ (e.g. ep01) or JSON path.")
    parser.add_argument("--mp4", default="", help="Direct MP4 path (for compilations or saved artifacts).")
    parser.add_argument("--thumb", default="", help="Optional thumbnail JPEG path.")
    parser.add_argument("--title", default="", help="Override video title (max 100 chars).")
    parser.add_argument("--description", default="", help="Override description.")
    parser.add_argument("--chapters-file", default="", help="Optional chapters .txt to append into description.")
    parser.add_argument("--tags", default="", help="Comma-separated tags when using --mp4.")
    parser.add_argument("--category-id", default="24", help="YouTube categoryId (default 24 = Entertainment).")
    parser.add_argument("--publish-at", default="", help="Optional ISO-8601 UTC schedule time (e.g. 2026-12-28T14:30:00Z).")
    args = parser.parse_args()

    if args.mp4:
        desc = args.description
        if args.chapters_file and Path(args.chapters_file).exists():
            chapters = Path(args.chapters_file).read_text(encoding="utf-8").strip()
            if chapters:
                desc = (desc.rstrip() + "\n\nChapters:\n" + chapters).strip()
        tags = [t.strip() for t in args.tags.split(",") if t.strip()]
        upload_video_file(
            mp4_path=Path(args.mp4),
            title=args.title,
            description=desc,
            tags=tags,
            category_id=args.category_id,
            thumb_path=Path(args.thumb) if args.thumb else None,
            publish_at=args.publish_at,
        )
    elif args.episode:
        upload_episode(args.episode, publish_at=args.publish_at)
    else:
        raise ValueError("Provide either --episode or --mp4.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
