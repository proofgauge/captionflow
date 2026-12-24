# captionflow

**Studio-grade kinetic subtitles & word-level highlighted captions for documentary and YouTube production (CPU-only Python CLI + library + local Web UI).**

![captionflow animated demo](docs/demo.gif)

---

## Proof Sheet — All 6 Built-in Styles

![captionflow proof sheet](docs/proof-sheet.png)

---

## Features

- **Flexible Input Formats**: Parse `.srt`, `.vtt` (including WebVTT `<v Speaker>` voice tags and inline `<00:00:01.200>` word timestamps), and structured `.json` with explicit word-level timing. Automatically estimates proportional word timings (weighted by spoken length, CJK ideographs, and punctuation pauses) when given standard line-level SRT/VTT.
- **6 Broadcast & YouTube Styles**:
  1. `docu-clean` — Editorial Netflix/BBC documentary subtitles with soft feathered scrim, warm ivory typography, and subtle active-word luminance + gold underline.
  2. `word-pop` — Modern YouTube kinetic captions with a vibrant rounded active-word highlight pill and smooth pop easing.
  3. `karaoke-sweep` — Pixel-accurate horizontal color sweep filling each word in sync with speech inside an obsidian glass bar.
  4. `typewriter-archival` — Historical transcript dossier in crisp monospace with live timecode header, archival amber accent rule, character-by-character reveal, and blinking cursor.
  5. `speaker-badge` — Color-coded speaker nameplate pill paired with a clean two-tier broadcast subtitle bar and custom speaker color mapping.
  6. `shorts-bold` — High-impact 9:16 vertical captions with chunky uppercase display type, heavy outline, safe-zone clearance for Shorts/Reels UI, and punchy active-word bounce.
- **Typography & Layout**: Optically balanced multi-line wrapping, automatic Latin + CJK font resolution, kinsoku-aware line breaks, configurable broadcast safe-zone margins, and 2x supersampled anti-aliasing.
- **Production Exports**: Numbered RGBA PNG frame sequences, optimized animated GIF, **transparent-alpha WebM (VP9 `yuva420p`)** ready to drop into Premiere/Resolve/Final Cut, and H.264 MP4 (standalone or burned onto a background image/video via FFmpeg).
- **Local Studio Web UI**: Run `captionflow studio` for a clean dark-mode local editor with live frame scrubbing, style switching, safe-zone guide toggle, and one-click export.

---

## Installation

```bash
pip install -e .
```

For video exports (`.webm` alpha and `.mp4`), ensure `ffmpeg` is installed on your `PATH`.

---

## Quick Start (CLI)

```bash
# List all built-in styles
captionflow styles

# Inspect parsed cues and estimated word timings as JSON
captionflow inspect subtitles.srt

# Render a single preview frame
captionflow preview subtitles.srt -o preview.png --style docu-clean -t 2.1

# Render transparent-alpha WebM overlay for NLE timeline
captionflow render subtitles.srt -o overlay.webm --style word-pop --fps 30

# Burn captions onto an existing MP4 video
captionflow render subtitles.srt -o final.mp4 --style speaker-badge --background raw.mp4 \
  --speaker-color "DR. VANCE=#0EA5E9" --speaker-color "HOST=#F59E0B"

# Render 9:16 vertical Shorts captions
captionflow render shorts.srt -o shorts.mp4 --style shorts-bold --width 1080 --height 1920

# Launch the local dark-mode Studio Web UI
captionflow studio --port 8765
```

---

## Python Library Usage

```python
from captionflow import RenderConfig, export_webm_alpha, load_captions, render_frame

track = load_captions("interview.srt")
config = RenderConfig(
    width=1920,
    height=1080,
    fps=30.0,
    style="speaker-badge",
    speaker_colors={"DR. ELENA VANCE": "#0EA5E9"},
)

# Single RGBA PIL.Image frame at t=2.0s
frame = render_frame(track, t=2.0, config=config)
frame.save("frame.png")

# Full transparent-alpha VP9 WebM overlay
export_webm_alpha(track, "captions-overlay.webm", config)
```

---

## License

MIT License — Copyright (c) 2026 proofgauge.
