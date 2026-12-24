"""Built-in studio caption styles and color utilities."""

from __future__ import annotations

import hashlib

from .models import SafeZone, StyleSpec

SPEAKER_PALETTE: list[tuple[int, int, int, int]] = [
    (14, 165, 233, 255),   # Sky Cyan
    (245, 158, 11, 255),   # Warm Amber
    (16, 185, 129, 255),   # Emerald
    (244, 63, 94, 255),    # Coral Rose
    (139, 92, 246, 255),   # Electric Violet
    (236, 72, 153, 255),   # Magenta
    (34, 211, 238, 255),   # Aqua
    (251, 146, 60, 255),   # Tangerine
]


def parse_color(
    value: str | tuple[int, ...],
    default: tuple[int, int, int, int] = (255, 255, 255, 255),
) -> tuple[int, int, int, int]:
    """Parse hex '#RGB', '#RRGGBB', '#RRGGBBAA' or RGBA tuple into (r, g, b, a)."""
    if isinstance(value, tuple):
        if len(value) == 3:
            return (int(value[0]), int(value[1]), int(value[2]), 255)
        if len(value) >= 4:
            return (int(value[0]), int(value[1]), int(value[2]), int(value[3]))
        return default
    raw = str(value).strip().lstrip("#")
    if len(raw) == 3:
        r, g, b = (int(c * 2, 16) for c in raw)
        return (r, g, b, 255)
    if len(raw) == 6:
        return (int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16), 255)
    if len(raw) == 8:
        return (
            int(raw[0:2], 16),
            int(raw[2:4], 16),
            int(raw[4:6], 16),
            int(raw[6:8], 16),
        )
    return default


def resolve_speaker_color(
    speaker: str | None,
    custom_map: dict[str, str] | None = None,
    fallback: tuple[int, int, int, int] = (14, 165, 233, 255),
) -> tuple[int, int, int, int]:
    """Return a consistent high-contrast RGBA color for a speaker name."""
    if not speaker:
        return fallback
    if custom_map:
        for k, v in custom_map.items():
            if k.strip().lower() == speaker.strip().lower():
                return parse_color(v, fallback)
    digest = hashlib.sha256(speaker.strip().lower().encode("utf-8")).digest()
    return SPEAKER_PALETTE[digest[0] % len(SPEAKER_PALETTE)]


STYLES: dict[str, StyleSpec] = {
    "docu-clean": StyleSpec(
        name="docu-clean",
        label="Docu Clean",
        description="Editorial Netflix/BBC documentary subtitles with soft feathered scrim, warm ivory type, and subtle active-word luminance lift.",
        category="Documentary",
        default_aspect="16:9",
        font_role="sans",
        font_weight=600,
        default_font_ratio=0.052,
        default_max_lines=2,
        default_max_words_per_line=None,
        default_position="bottom",
        default_safe_zone=SafeZone(left=0.10, right=0.10, top=0.06, bottom=0.075),
        base_text_color=(232, 229, 220, 235),
        active_text_color=(255, 255, 255, 255),
        accent_color=(229, 193, 108, 255),
        stroke_color=(10, 12, 16, 210),
        stroke_ratio=0.032,
        shadow_color=(0, 0, 0, 190),
        panel_color=(10, 12, 16, 150),
    ),
    "word-pop": StyleSpec(
        name="word-pop",
        label="Word Pop",
        description="Modern YouTube kinetic captions with a vibrant rounded highlight pill and smooth pop scale on the active word.",
        category="YouTube",
        default_aspect="16:9",
        font_role="display",
        font_weight=800,
        default_font_ratio=0.052,
        default_max_lines=2,
        default_max_words_per_line=6,
        default_position="bottom",
        default_safe_zone=SafeZone(left=0.08, right=0.08, top=0.06, bottom=0.085),
        base_text_color=(248, 250, 252, 255),
        active_text_color=(255, 255, 255, 255),
        accent_color=(37, 99, 235, 255),
        stroke_color=(8, 10, 16, 240),
        stroke_ratio=0.068,
        shadow_color=(0, 0, 0, 200),
        panel_color=(15, 23, 42, 0),
    ),
    "karaoke-sweep": StyleSpec(
        name="karaoke-sweep",
        label="Karaoke Sweep",
        description="Pixel-accurate horizontal color sweep filling each word in sync with speech inside a sleek obsidian glass bar.",
        category="Kinetic",
        default_aspect="16:9",
        font_role="sans",
        font_weight=700,
        default_font_ratio=0.048,
        default_max_lines=2,
        default_max_words_per_line=7,
        default_position="bottom",
        default_safe_zone=SafeZone(left=0.09, right=0.09, top=0.06, bottom=0.08),
        base_text_color=(172, 182, 198, 235),
        active_text_color=(250, 204, 21, 255),
        accent_color=(250, 204, 21, 255),
        stroke_color=(6, 10, 18, 220),
        stroke_ratio=0.04,
        shadow_color=(0, 0, 0, 180),
        panel_color=(12, 16, 24, 210),
    ),
    "typewriter-archival": StyleSpec(
        name="typewriter-archival",
        label="Typewriter Archival",
        description="Historical transcript dossier in crisp monospace with timecode header, archival amber rule, sequential reveal, and cursor.",
        category="Archival",
        default_aspect="16:9",
        font_role="mono",
        font_weight=600,
        default_font_ratio=0.042,
        default_max_lines=3,
        default_max_words_per_line=None,
        default_position="bottom",
        default_safe_zone=SafeZone(left=0.09, right=0.09, top=0.06, bottom=0.075),
        base_text_color=(236, 232, 220, 255),
        active_text_color=(255, 251, 235, 255),
        accent_color=(217, 119, 6, 255),
        stroke_color=(0, 0, 0, 0),
        stroke_ratio=0.0,
        shadow_color=(0, 0, 0, 165),
        panel_color=(15, 18, 24, 228),
    ),
    "speaker-badge": StyleSpec(
        name="speaker-badge",
        label="Speaker Badge",
        description="Color-coded speaker nameplate pill paired with a clean two-tier broadcast subtitle panel for interviews and panels.",
        category="Broadcast",
        default_aspect="16:9",
        font_role="sans",
        font_weight=600,
        default_font_ratio=0.047,
        default_max_lines=2,
        default_max_words_per_line=None,
        default_position="bottom",
        default_safe_zone=SafeZone(left=0.08, right=0.08, top=0.06, bottom=0.075),
        base_text_color=(238, 242, 248, 245),
        active_text_color=(255, 255, 255, 255),
        accent_color=(14, 165, 233, 255),
        stroke_color=(0, 0, 0, 0),
        stroke_ratio=0.0,
        shadow_color=(0, 0, 0, 175),
        panel_color=(14, 19, 28, 224),
    ),
    "shorts-bold": StyleSpec(
        name="shorts-bold",
        label="Shorts Bold",
        description="High-impact 9:16 vertical captions with chunky uppercase display type, heavy outline, and punchy active-word pop.",
        category="Vertical / Shorts",
        default_aspect="9:16",
        font_role="display",
        font_weight=900,
        default_font_ratio=0.074,
        default_max_lines=2,
        default_max_words_per_line=3,
        default_position="center",
        default_safe_zone=SafeZone(left=0.08, right=0.08, top=0.14, bottom=0.22),
        base_text_color=(255, 255, 255, 255),
        active_text_color=(250, 204, 21, 255),
        accent_color=(250, 204, 21, 255),
        stroke_color=(8, 8, 12, 255),
        stroke_ratio=0.095,
        shadow_color=(0, 0, 0, 230),
        panel_color=(0, 0, 0, 0),
    ),
}


def get_style(name: str) -> StyleSpec:
    """Look up a built-in style by name."""
    key = name.strip().lower()
    if key not in STYLES:
        available = ", ".join(sorted(STYLES.keys()))
        raise ValueError(f"Unknown style {name!r}. Available styles: {available}")
    return STYLES[key]


def list_styles() -> list[StyleSpec]:
    """Return all built-in styles in display order."""
    return list(STYLES.values())
