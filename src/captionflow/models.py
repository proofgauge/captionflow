"""Core data models for captionflow."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class WordTiming:
    """A single word or CJK token with start and end timestamps in seconds."""

    text: str
    start: float
    end: float
    is_cjk: bool = False
    trailing_space: bool = True

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    def progress_at(self, t: float) -> float:
        """Return 0.0 before start, 0..1 during word, 1.0 after end."""
        if t <= self.start:
            return 0.0
        if t >= self.end or self.end <= self.start:
            return 1.0
        return (t - self.start) / (self.end - self.start)

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "start": round(self.start, 4),
            "end": round(self.end, 4),
        }


@dataclass
class CaptionCue:
    """A single subtitle cue containing text, optional speaker, and word timings."""

    index: int
    start: float
    end: float
    text: str
    speaker: str | None = None
    words: list[WordTiming] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    def active_at(self, t: float) -> bool:
        return self.start <= t < self.end

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "index": self.index,
            "start": round(self.start, 4),
            "end": round(self.end, 4),
            "text": self.text,
            "words": [w.to_dict() for w in self.words],
        }
        if self.speaker:
            data["speaker"] = self.speaker
        if self.meta:
            data["meta"] = self.meta
        return data


@dataclass
class CaptionTrack:
    """An ordered sequence of caption cues."""

    cues: list[CaptionCue] = field(default_factory=list)
    title: str | None = None
    language: str = "auto"

    @property
    def duration(self) -> float:
        if not self.cues:
            return 0.0
        return max(c.end for c in self.cues)

    @property
    def speakers(self) -> list[str]:
        seen: list[str] = []
        for cue in self.cues:
            if cue.speaker and cue.speaker not in seen:
                seen.append(cue.speaker)
        return seen

    def cue_at(self, t: float) -> CaptionCue | None:
        for cue in self.cues:
            if cue.start <= t < cue.end:
                return cue
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "language": self.language,
            "duration": round(self.duration, 4),
            "speakers": self.speakers,
            "cues": [c.to_dict() for c in self.cues],
        }


@dataclass(frozen=True)
class SafeZone:
    """Broadcast & YouTube safe-zone margins as fractions of frame dimensions."""

    left: float = 0.08
    right: float = 0.08
    top: float = 0.06
    bottom: float = 0.08

    def content_rect(self, width: int, height: int) -> tuple[int, int, int, int]:
        """Return (x0, y0, x1, y1) inside safe margins."""
        x0 = int(round(width * self.left))
        y0 = int(round(height * self.top))
        x1 = int(round(width * (1.0 - self.right)))
        y1 = int(round(height * (1.0 - self.bottom)))
        return (x0, y0, max(x0 + 1, x1), max(y0 + 1, y1))


@dataclass
class RenderConfig:
    """Configuration for rendering a caption track into RGBA frames."""

    width: int = 1920
    height: int = 1080
    fps: float = 30.0
    style: str = "docu-clean"
    font_size: int | None = None
    font_family: str | None = None
    max_lines: int = 2
    max_words_per_line: int | None = None
    safe_zone: SafeZone = field(default_factory=SafeZone)
    speaker_colors: dict[str, str] = field(default_factory=dict)
    accent_color: str | None = None
    text_color: str | None = None
    background_color: tuple[int, int, int, int] = (0, 0, 0, 0)
    show_safe_zone: bool = False
    supersample: int = 2
    position: str = "bottom"  # "bottom" | "center" | "top"
    vertical_offset: float = 0.0  # fraction of height (-up, +down)
    fade_in: float = 0.08
    fade_out: float = 0.08


@dataclass(frozen=True)
class StyleSpec:
    """Metadata and default typography parameters for a built-in caption style."""

    name: str
    label: str
    description: str
    category: str
    default_aspect: str
    font_role: str  # "sans" | "display" | "mono" | "serif"
    font_weight: int
    default_font_ratio: float  # relative to frame height (or min dim for vertical)
    default_max_lines: int
    default_max_words_per_line: int | None
    default_position: str
    default_safe_zone: SafeZone
    base_text_color: tuple[int, int, int, int]
    active_text_color: tuple[int, int, int, int]
    accent_color: tuple[int, int, int, int]
    stroke_color: tuple[int, int, int, int]
    stroke_ratio: float
    shadow_color: tuple[int, int, int, int]
    panel_color: tuple[int, int, int, int]
