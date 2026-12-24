"""Upload a rendered HyperFrames MP4 directly to YouTube via Data API v3.

Reuses the exact OAuth secret helpers from scripts/upload_youtube.py
(YOUTUBE_TOKEN_JSON or YOUTUBE_CLIENT_ID / SECRET / REFRESH_TOKEN).
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from upload_youtube import SCOPES, build_tags, load_oauth_credentials  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload HyperFrames MP4 to YouTube.")
    parser.add_argument("--video", required=True, help="Path to finished MP4.")
    parser.add_argument(
        "--title",
        default="Secret Wars Ep 2: Aakhiri Bagawat Aur Doom Ka Patan | Hindi Anime Story",
    )
    parser.add_argument(
        "--description",
        default=(
            "Secret Wars Ep 2: Aakhiri Bagawat Aur Doom Ka Patan\n\n"
            "थॉर कॉर्प्स का हमला, वांडा का बर्फ़ से बाहर निकलना, वर्ल्ड हार्ट का राज़, "
            "डॉक्टर स्ट्रेंज की कुर्बानी और डूम के नकाब के पीछे छुपी आखिरी हँसी!\n\n"
            "#SecretWars #DoctorDoom #ScarletWitch #HindiAnime #DramaUnwindStudio"
        ),
    )
    parser.add_argument(
        "--tags",
        default="Secret Wars,Secret Wars Ep 2,God Emperor Doom,Wanda,Doctor Strange,Hindi Anime Story,DramaUnwind Studio",
    )
    parser.add_argument("--privacy", choices=["private", "unlisted", "public"], default=None)
    args = parser.parse_args()

    mp4_path = Path(args.video)
    if not mp4_path.exists():
        raise FileNotFoundError(f"Video not found: {mp4_path}")

    privacy = (args.privacy or os.getenv("YOUTUBE_PRIVACY_STATUS", "private")).strip().lower()
    if privacy not in ("private", "unlisted", "public"):
        privacy = "private"

    client_id, client_secret, refresh_token = load_oauth_credentials()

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

    title = args.title.strip()[:100]
    description = args.description.strip()[:4950]
    tags = build_tags([t.strip() for t in args.tags.split(",") if t.strip()])

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": "24",
            "defaultAudioLanguage": "hi",
            "defaultLanguage": "hi",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": True,
        },
    }

    media = MediaFileUpload(str(mp4_path), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    req = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    print(f"Uploading {mp4_path.name} ({mp4_path.stat().st_size / (1024 * 1024):.2f} MB) as {privacy}...", flush=True)
    response = None
    try:
        while response is None:
            status, response = req.next_chunk()
            if status:
                print(f"  Progress: {int(status.progress() * 100)}%", flush=True)
    except HttpError as err:
        if "containsSyntheticMedia" in str(err):
            print("[WARN] Retrying without containsSyntheticMedia...", flush=True)
            body["status"].pop("containsSyntheticMedia", None)
            req = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
            while response is None:
                status, response = req.next_chunk()
        else:
            raise

    vid_id = response["id"]
    print(f"YOUTUBE UPLOAD COMPLETE: https://youtu.be/{vid_id} (privacy={privacy})", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
