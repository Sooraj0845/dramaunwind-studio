# Secret Wars Zero-Investment Automated Pipeline

A standalone, CPU-friendly **Anime / 3D-style** automated video generation and YouTube publishing pipeline added **alongside** the existing daily **Sharma Niwas** automation (`.github/workflows/pipeline.yml` remains completely untouched and running daily at `1:15 PM IST`).

## Audit: What Was Already Setup vs Newly Added

### Already Setup in `Sooraj0845/dramaunwind-studio`
- Live daily **Sharma Niwas** automation (`.github/workflows/pipeline.yml` — Runs #57–#61 all green, `Ep 20–22` scheduled cleanly).
- All **75 original Secret Wars scripts** (`app/data/secret_wars/predictions.py`, `saga_part1_3.py`, `saga_part4_6.py`).
- All required Python packages already listed in `requirements.txt` (`edge-tts`, `pillow`, `google-api-python-client`, `google-auth-oauthlib`, `google-auth-httplib2`, `python-dotenv`, `imageio-ffmpeg`).
- Existing YouTube OAuth secrets (`YOUTUBE_TOKEN_JSON`, `YOUTUBE_CLIENT_SECRETS_JSON`) on GitHub Actions.

### Newly Added (Zero-Investment Secret Wars Pipeline)
- **`scripts/generate_voice.py`** — Async `edge-tts` primary synthesizer (`hi-IN-MadhurNeural` default, switchable to `en-US-ChristopherNeural` or any voice) with optional `kokoro-onnx` fallback → `output/<id>.mp3`, synced `output/<id>.srt`, and `output/<id>_timings.json`.
- **`scripts/render_video.py`** — `ffprobe` (with `imageio-ffmpeg` fallback) duration detection, procedural dark anime/3D cinematic backgrounds (Pillow + NumPy) when `assets/backgrounds/<file>` is absent, FFmpeg `zoompan` motion, burned-in Devanagari-safe SRT captions, `libx264 -pix_fmt yuv420p -c:a aac -preset fast -crf 22` → `output/<id>.mp4` (`1920x1080` or `1080x1920`).
- **`scripts/get_refresh_token.py`** — One-time local OAuth Desktop flow helper printing `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, and `YOUTUBE_REFRESH_TOKEN`.
- **`scripts/upload_youtube.py`** — Resumable YouTube Data API v3 uploader (`categoryId: "24"`, `YOUTUBE_PRIVACY_STATUS` defaulting to `"private"`), supporting **both** `YOUTUBE_CLIENT_ID`/`SECRET`/`REFRESH_TOKEN` **and** existing `YOUTUBE_TOKEN_JSON`/`YOUTUBE_CLIENT_SECRETS_JSON` secrets!
- **`scripts/run_pipeline.py`** — CLI orchestrator (`--episode ep01`, `--skip-upload`, `--tts edge|kokoro`, `--aspect-ratio 16:9|9:16`).
- **`scripts/export_secret_wars_episodes.py`** — Regenerates **`episodes/ep01.json` .. `episodes/ep10.json`** (all **75** original episodes → **10** movie-style `5–8 min` `16:9` Hindi episodes, `470` beats total) + `episodes/smoke_test.json`.
- **`assets/backgrounds/README.md`** — Guide for dropping custom anime/3D images or looping clips.
- **`.github/workflows/secret_wars_pipeline.yml`** — GitHub Actions workflow (`workflow_dispatch`, `ubuntu-latest`, Python 3.12, FFmpeg + Devanagari fonts, 7-day artifact upload, commented-out `schedule` cron).
- **`.gitignore`** — Added `output/` and `client_secret.json` while keeping all existing ignores intact.

## Quick Local Run
```bash
python -m py_compile scripts/*.py
python scripts/run_pipeline.py --episode ep01 --skip-upload
```

## Exact 3 Manual Steps (For Uploading via Standalone Secrets)
1. **Generate OAuth Refresh Token** *(skip if using existing `YOUTUBE_TOKEN_JSON` secret already on GitHub!)*: Download your Desktop OAuth JSON from Google Cloud Console as `client_secret.json`, run `python scripts/get_refresh_token.py`, and copy the 3 printed values.
2. **Add GitHub Secrets** (`Settings → Secrets and variables → Actions`): `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN` *(or rely on the repo's existing `YOUTUBE_TOKEN_JSON` which `upload_youtube.py` already detects automatically!)*.
3. **Trigger the Workflow**: Open **Actions → Secret Wars Automated Video Pipeline → Run workflow**, pick `episode` (`ep01`–`ep10` or `smoke_test`), toggle `skip_upload` (`true` for preview artifact or `false` to upload as `private`), and run!
