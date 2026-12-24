"""captionflow — Studio-grade kinetic subtitles & word-level highlighted captions."""

from __future__ import annotations

from .exporter import (
    export_auto,
    export_gif,
    export_mp4,
    export_png_sequence,
    export_webm_alpha,
    iter_frames,
)
from .models import CaptionCue, CaptionTrack, RenderConfig, SafeZone, StyleSpec, WordTiming
from .parsers import (
    estimate_word_timings,
    format_timestamp,
    load_captions,
    parse_captions,
    parse_json,
    parse_srt,
    parse_timestamp,
    parse_vtt,
)
from .renderer import render_frame
from .styles import STYLES, get_style, list_styles, resolve_speaker_color

__version__ = "1.0.0"

__all__ = [
    "__version__",
    "CaptionCue",
    "CaptionTrack",
    "RenderConfig",
    "SafeZone",
    "STYLES",
    "StyleSpec",
    "WordTiming",
    "estimate_word_timings",
    "export_auto",
    "export_gif",
    "export_mp4",
    "export_png_sequence",
    "export_webm_alpha",
    "format_timestamp",
    "get_style",
    "iter_frames",
    "list_styles",
    "load_captions",
    "parse_captions",
    "parse_json",
    "parse_srt",
    "parse_timestamp",
    "parse_vtt",
    "render_frame",
    "resolve_speaker_color",
]
