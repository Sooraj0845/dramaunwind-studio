# DramaUnwind Studio — Zero-Budget Autonomous YouTube Automation

**Channel:** https://www.youtube.com/@dramaunwindstudio  
**Tagline:** *Every Story Has Another Side.*  
**Budget:** ₹0 (strictly free, open-source, and zero-billing tools only)

## What This System Does
DramaUnwind Studio is a modular, crash-resumable Python + FastAPI + SQLite + FFmpeg automation suite designed to produce and publish **8 Hindi/Hinglish YouTube Shorts per week** across four content divisions:
1. **Mythology & Epic Stories** (`mythology`) — Ramayan/Mahabharat-inspired original what-ifs & ancient mysteries (clearly labeled fiction vs. tradition).
2. **Mystery & Suspense** (`mystery`) — Original psychological mysteries, strange historical incidents & unexplained phenomena.
3. **Relatable Comedy & Mini-Sitcoms** (`comedy`) — Indian family, couples, village/urban life with recurring characters & punchlines.
4. **Science, AI & Future What-If** (`science`) — AI futures, time travel, space & alternate realities.

## Verified Target Hardware Profile
- **OS:** Windows 11 (AMD64), 12 logical CPU cores
- **RAM:** 15.65 GB
- **GPU:** NVIDIA GeForce RTX 2050 (4 GB VRAM, CUDA 13.3)
- **Recommended Install Drive:** `D:\dramaunwind-studio` (`D:\` has ~151.9 GB free vs. ~15.1 GB free on `C:\`)

## Honest ₹0 Architecture & Limitations
- **Script Generation:** Modular adapter supporting **Google Gemini Free Tier** (`GEMINI_API_KEY`, rate-limited, no billing), **Local Ollama** (`llama3.2:3b` / `qwen2.5:3b`, fits 4 GB VRAM), and an **Offline Story-Graph Fallback** (never silently falls back to paid APIs).
- **Voiceover:** Supports **Piper TTS** (offline Hindi ONNX models like `hi_IN-rohan-medium`), optional **Edge-TTS** (`hi-IN-MadhurNeural` / `hi-IN-SwaraNeural`), and safe offline fallback. *(Honest note: Free Piper Hindi voices are clear and fast, though less expressive than commercial voice actors.)*
- **Visuals:** On a 4 GB VRAM RTX 2050, heavy video-diffusion models cannot run locally. The system includes a **100% offline OpenCV/NumPy/Pillow Kinetic Motion-Graphic Engine** (genre-specific shaders, particles, typography, and parallax framing) plus optional **SD 1.5 / ComfyUI** and **free-tier Hugging Face Inference** image adapters.
- **Audio & Music:** Built-in **Procedural Synth & SFX Generator** (100% original WAV drones, plucks, risers, impacts) + **`audio/license_registry.json`** to track licenses and block unverified/copyrighted audio.
- **Video Rendering:** Uses `FFmpeg` (auto-detects system `ffmpeg` or `imageio-ffmpeg`) to render **1080×1920 (9:16), H.264, AAC, 30 FPS, 35–60s MP4** with **4 distinct genre editing styles**, audio ducking, and burned-in ASS/SRT subtitles.
- **Scheduling & Always-On Limitation:** A ₹0 local setup uses Windows Task Scheduler (`scripts/install_windows_task.ps1`) or the built-in APScheduler/loop. **Your laptop must be powered on and online when generation/upload runs.** Once uploaded to YouTube with `privacyStatus=private` and `publishAt`, YouTube handles the 7:00 PM IST public release even if your laptop is turned off!
- **YouTube API Verification Note:** Unverified Google OAuth apps in *Testing* mode can upload videos, but YouTube restricts videos uploaded by unverified apps to **private** until your Google Cloud project completes YouTube API audit/verification (or you publish manually in YouTube Studio). Custom thumbnails also require your YouTube channel to have phone verification enabled.

## Quick Setup Option A: GitHub Actions Cloud-Only Mode (Zero Local Files / ₹0)
1. Create a new GitHub repository (public repo = unlimited free Actions minutes & free GitHub Pages; private repo = 2,000 free mins/month) and upload the extracted files from `dramaunwind-studio-project.zip`.
2. In **Google Cloud Console** (free), enable **YouTube Data API v3**, create an OAuth 2.0 Client ID (Web or Desktop), and add `https://developers.google.com/oauthplayground` as an Authorized Redirect URI if using OAuth Playground.
3. Open **Google OAuth 2.0 Playground** (`https://developers.google.com/oauthplayground/`), click the gear icon → check **"Use your own OAuth credentials"**, enter your Client ID & Client Secret, authorize scopes `https://www.googleapis.com/auth/youtube.upload` and `https://www.googleapis.com/auth/youtube.readonly`, exchange for tokens, and build your `YOUTUBE_TOKEN_JSON` secret:
   ```json
   {
     "token": "",
     "refresh_token": "YOUR_REFRESH_TOKEN",
     "token_uri": "https://oauth2.googleapis.com/token",
     "client_id": "YOUR_CLIENT_ID",
     "client_secret": "YOUR_CLIENT_SECRET",
     "scopes": [
       "https://www.googleapis.com/auth/youtube.upload",
       "https://www.googleapis.com/auth/youtube.readonly"
     ]
   }
   ```
4. In GitHub **Settings → Secrets and variables → Actions**, add:
   - `YOUTUBE_TOKEN_JSON` (required for YouTube upload)
   - `GEMINI_API_KEY` (optional free AI Studio key)
   - `HF_API_TOKEN` (optional free Hugging Face token)
   - `NOTIFY_WEBHOOK_URL` (optional Discord/Telegram webhook)
5. Edit `schedule_config.json` directly in GitHub's web editor anytime to adjust days, time, duration, or weekly count.
6. Enable **Settings → Pages → Deploy from a branch (`main` / `/docs`)** to view your live dark-gold status dashboard (`docs/index.html` + `docs/state.json`), and trigger a manual test run from **Actions → DramaUnwind Studio Autonomous Pipeline → Run workflow**.

## Quick Setup Option B: Local Windows Mode (`D:\dramaunwind-studio`)
1. Extract the project archive to `D:\dramaunwind-studio`.
2. Create a virtual environment and install dependencies:
   ```powershell
   cd D:\dramaunwind-studio
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` and configure your free settings (`DASHBOARD_TOKEN`, optional `GEMINI_API_KEY`, YouTube OAuth client JSON path).
4. Run automated tests:
   ```powershell
   python -m unittest discover -s tests -v
   ```
5. Start the FastAPI dashboard & API server:
   ```powershell
   uvicorn app.api.server:app --host 127.0.0.1 --port 8000
   ```
6. Open `http://127.0.0.1:8000`, authorize your YouTube channel via official OAuth, configure your schedule, and start automation.

## Secret Wars Standalone Long-Form / Shorts Pipeline
See [SECRET_WARS_PIPELINE.md](SECRET_WARS_PIPELINE.md) for the zero-investment `edge-tts` + `FFmpeg` + GitHub Actions pipeline (`scripts/`, `episodes/ep01.json`–`ep10.json`, `assets/backgrounds/`, and `.github/workflows/secret_wars_pipeline.yml`).
