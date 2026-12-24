# MyJarvis Brag (`/brag`) Launch Video Guide

Adapted from `MapBible/brag-output/Brag.md` for MyJarvis.

## Global Skills & Tools

- Global skills root: `C:\Users\Marco\.gemini\config\skills\` (`brag`, `brag-slim`, `hyperframes`, `hyperframes-cli`, `hyperframes-registry`, `media-use`)
- Local MyJarvis skills:
  - `brag-env-check`: verifies `node`, `ffmpeg`, `ffprobe`, `npx`, Google Chrome, and bundled `.mp3` music tracks.
  - `brag-launch-plan`: generates `brag-plan.md`, `composition-brief.md`, `share-copy.txt`, and `composition/index.html` into `~/.openjarvis/brag_outputs/<slug>_<id>/`.

## Options

- `--tone`: `default`, `polished`, `yc-parody`, `chaotic`, `deadpan`, `cinematic`, `app-store`
- `--format`: `landscape` (`1920x1080`), `vertical` (`1080x1920`), `square` (`1080x1080`)
- `--duration`: target duration in seconds (default `20`)
- `--no-music` / `--no-sfx`: disable background music or sound effects

## Git Isolation

`.gitignore` excludes `brag-output/` and `brag-output-*/` so generated launch videos and staging compositions are never committed.
