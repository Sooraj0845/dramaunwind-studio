# HyperFrames + FFmpeg + Whisper Pipeline

Automated multi-plane 2.5D anime parallax pipeline running on GitHub Actions (`ubuntu-latest`):

1. **Whisper (`openai/whisper`)** — `scripts/whisper_captions.py` generates exact word/phrase Hindi timestamps (`.json` + `.srt`).
2. **HyperFrames (`heygen-com/hyperframes` `0.10.68`)** — `scripts/build_composition.py` builds a deterministic HTML/CSS/SVG/GSAP multi-plane parallax composition (`index.html`) using the dark anime artwork in `assets/backgrounds/`.
3. **FFmpeg** — `scripts/finalize_video.py` mixes the uploaded voiceover + dark orchestral score/SFX and masters to `-14 LUFS`.

No "Director's Cut" overlay text is added anywhere in the video.
