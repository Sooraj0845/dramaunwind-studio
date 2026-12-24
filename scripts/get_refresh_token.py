"""One-time local OAuth helper to generate YouTube Data API v3 refresh token credentials.

Place your Google Cloud Desktop OAuth client file at ./client_secret.json and run:
    python scripts/get_refresh_token.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def main() -> int:
    secret_path = Path("client_secret.json")
    if not secret_path.exists():
        print(
            "ERROR: client_secret.json not found in current directory.\n"
            "Download your OAuth 2.0 Desktop client JSON from Google Cloud Console "
            "and save it as ./client_secret.json.",
            file=sys.stderr,
        )
        return 1

    from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore

    flow = InstalledAppFlow.from_client_secrets_file(str(secret_path), scopes=SCOPES)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")

    raw = json.loads(secret_path.read_text(encoding="utf-8"))
    client_cfg = raw.get("installed") or raw.get("web") or {}
    client_id = creds.client_id or client_cfg.get("client_id", "")
    client_secret = creds.client_secret or client_cfg.get("client_secret", "")
    refresh_token = creds.refresh_token or ""

    print("\n=== COPY THESE INTO GITHUB ACTIONS SECRETS ===")
    print(f"YOUTUBE_CLIENT_ID={client_id}")
    print(f"YOUTUBE_CLIENT_SECRET={client_secret}")
    print(f"YOUTUBE_REFRESH_TOKEN={refresh_token}")
    print("==============================================")
    if not refresh_token:
        print("WARN: No refresh_token returned. Revoke old app access in your Google Account and rerun.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
