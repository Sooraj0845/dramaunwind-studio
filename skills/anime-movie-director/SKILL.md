---
name: anime-movie-director
description: Reusable end-to-end Hindi/English dark anime motion-comic movie pipeline for YouTube (character bible, Director's Cut screenplay rules, 2.5D VFX presets, multi-character voice FX, auto-thumbnail, and zero-Wan Colab T4 hero-clip bridge).
---

# Anime Movie Director Skill (DramaUnwind Studio)

Use this skill whenever building a new episode (`ep02`..`ep10`) or a brand-new dark anime series inside `Sooraj0845/dramaunwind-studio` (while keeping Sharma Niwas `.github/workflows/pipeline.yml` untouched).

## Core Policy
- **NO Wan models anywhere** (user preference + T4 speed). Use **`Lightricks/LTX-Video`** (primary, fast ~2–4 min/clip on free Colab T4) or **`stabilityai/stable-video-diffusion-img2vid`** (14-frame FP16 fallback).
- **Zero actor/celebrity likeness prompts.** Always describe original stylized dark anime archetypes from `character_bible.json` to avoid generation blocks.
- **Zero clutter on user's PC.** Code, keyframes, notebooks, and outputs live in GitHub / GitHub Actions artifacts.
- **Upload as `private` first** (`YOUTUBE_PRIVACY_STATUS=private`) with an auto-generated `1280x720` movie-poster thumbnail (`output/<id>_thumb.jpg`).

## 1. Screenplay & Pacing Rules
1. **3-Second Cold-Open Hook:** Scene 1 MUST open on shock, catastrophe, or mystery + `punch_shake` + `impact_flash` + `thunder`/`boom` SFX. Never open with "नमस्ते दोस्तों" or channel intros.
2. **Movie, Not Explainer:** Write crisp cinematic dialogue and vivid sensory narration. Alternate speaker beats (`NARRATOR` ↔ `DOOM` / `STEVE` / `REED` / `FURY` / `STRANGER` / `SUSAN`).
3. **Silence Drops:** Use `"music_cue": "silence"` right before Doom's coldest lines or plot twists so the line hits like a theater cut.
4. **Chapter Structure:** 3–4 short chapters per 4–6 minute episode (`"show_chapter_card": true` + crisp Hindi `"chapter_title"`).
5. **Hero Shot Tagging:** Tag **5–6 peak visual scenes** per episode with:
   ```json
   "hero_animate": true,
   "motion_prompt": "Slow dramatic push-in, emerald flames flickering, tattered cape billowing in ash storm, smooth anime motion, steady linework"
   ```
   Run `python scripts/export_hero_manifest.py --episode ep01` to generate `episodes/ep01_hero_shots.json` for the Colab T4 animator notebook.

## 2. Visual & VFX Choreography Grammar
| Field | Allowed Values | When to Use |
| :--- | :--- | :--- |
| `camera` | `zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `punch_shake` | Alternate direction every beat; `punch_shake` only on impacts/rage/reveals |
| `focus_crop` | `"full"`, `"upper_center"`, `"lower_left"`, `"right_third"`, `"tight_center"`, `"flip"` | Frame distinct close-up/medium/wide angles when reusing an artwork |
| `particles` | `embers`, `snow`, `speed_lines` | `embers` for battle/doom, `snow` for sorrow/quiet, `speed_lines` for clashes |
| `vfx` | `none`, `lightning`, `rain`, `flicker`, `glitch` | `lightning` on sky/hammer, `rain` on tragedy/exile, `flicker` on fire/throne, `glitch` on memory/twist |
| `impact_flash` | `true` / `false` | Dramatic hits paired with `thunder`, `boom`, or `glass_shatter` |

## 3. Multi-Character Voice Cast & Audio Standards
- **Cast (`scripts/generate_voice.py`):** `NARRATOR`, `DOOM` (metallic iron-mask echo + `-14%/-17Hz`), `STEVE`, `REED`, `FURY` (bunker radio punch), `STRANGER`, `WANDA`, `SUSAN`.
- **Dynamic Score (`scripts/sound_design.py`):** `dark_drone`, `tension_pulse`, `sorrow_strings`, `rebel_march`, `epic_climax`, `silence`.
- **SFX:** `thunder`, `boom`, `riser`, `heartbeat`, `metal_clang`, `portal`, `glass_shatter`, `crowd_roar`, `whoosh`.
- **Mastering:** Sidechain music ducking under dialogue + `loudnorm` target `-14` to `-16 LUFS`, peak `< -1.5 dB`.

## 4. Subtitle & Thumbnail Rules
- **Subtitles:** Balanced 2-line Hindi wrapping (`max_chars=56` for 16:9, zero 1-word orphans), character-colored text, dynamically positioned speaker pill badge (`\pos` computed from line count — zero overlap ever), smooth feathered scrim below 2.39:1 black cinema letterbox bars.
- **Thumbnail (`scripts/generate_thumbnail.py`):** `1280x720` high-contrast JPG from the hero keyframe, giant 2–4 word English/Hindi hook, emerald/gold accent glow, episode pill (`EP 1`), crisp dark outline.

## 5. End-to-End Workflow (A + B Hybrid)
1. Copy `episode_template.json` → `episodes/<id>.json` and author scenes using `character_bible.json`.
2. Place cohesive 16:9 dark anime keyframes in `assets/backgrounds/`.
3. Export hero-shot list: `python scripts/export_hero_manifest.py --episode <id>`.
4. *(Optional real moving hero clips)* Open `notebooks/SecretWars_Anime_I2V_Colab.ipynb` in Google Colab (T4 GPU), run **`LTX-Video`** (or **`SVD 1.0` 14-frame** fallback — **no Wan**), download the `.mp4` hero clips, and commit them into `assets/backgrounds/` (`render_video.py` automatically detects `.mp4`, boomerang-loops smoothly to match scene duration, upscales cleanly to 1080p, and layers scrim + subtitles!).
5. Dispatch `.github/workflows/secret_wars_pipeline.yml` on GitHub Actions (`episode=<id>`, `skip_upload=false`).
6. Verify `output/<id>.mp4`, `output/<id>.srt`, `output/<id>.mp3`, and `output/<id>_thumb.jpg` artifact + review the private upload in YouTube Studio before publishing!
