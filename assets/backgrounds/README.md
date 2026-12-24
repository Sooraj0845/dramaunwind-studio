# Anime / 3D Scene Backgrounds

Drop optional custom **Anime / 3D** images (`.png`, `.jpg`, `.webp`) or looping video clips (`.mp4`, `.mov`, `.webm`) here matching the `background_file` field inside each episode manifest (for example, `ep01_scene_000.png` or `ep01_scene_001.mp4`).

- **Recommended sizes:**
  - Landscape long-form (`16:9`): **`1920x1080`** (or `1344x768`)
  - Vertical Shorts (`9:16`): **`1080x1920`** (or `720x1280`)
- **Automatic fallback:** If a scene's `background_file` is missing, `scripts/render_video.py` automatically generates a sleek, dark-themed cinematic procedural anime/3D nebula background (matched to the scene's `mood` and aspect ratio) using Pillow + NumPy and animates it with FFmpeg `zoompan`.
- **Note on Git size:** `*.mp4` is gitignored by default outside `assets/flow_clips/`, so large video loops should stay local or in Google Drive; lightweight `.png`/`.jpg` panels can be committed if desired.
