"""Tests for smart line wrapping, CJK layout, and safe-zone constraints."""

from __future__ import annotations

from captionflow.layout import layout_caption, wrap_words
from captionflow.models import SafeZone
from captionflow.parsers import estimate_word_timings


def test_balanced_two_line_wrap() -> None:
    words = estimate_word_timings(
        "Beneath three meters of volcanic ash the archive survived intact", 0.0, 4.0
    )
    lines = wrap_words(words, max_width=520, font_size=36, max_lines=2, balanced=True)
    assert len(lines) == 2
    assert len(lines[0]) >= 3
    assert len(lines[1]) >= 3


def test_cjk_and_mixed_wrap() -> None:
    words = estimate_word_timings("東京の夜空に2026年の新しい星が輝いている。", 0.0, 4.0)
    lines = wrap_words(words, max_width=360, font_size=36, max_lines=2)
    assert 1 <= len(lines) <= 2
    # No line should start with forbidden punctuation
    for ln in lines:
        assert ln[0][2][0] not in "。、！？"


def test_layout_stays_inside_safe_zone() -> None:
    words = estimate_word_timings("Broadcast safe zone framing check for documentaries", 0.0, 3.0)
    sz = SafeZone(left=0.10, right=0.10, top=0.08, bottom=0.10)
    rect = sz.content_rect(1280, 720)
    layout = layout_caption(
        words=words,
        frame_width=1280,
        frame_height=720,
        safe_rect=rect,
        font_size=36,
        position="bottom",
    )
    assert layout.lines
    assert layout.block_x >= rect[0] - 1
    assert layout.block_x + layout.block_width <= rect[2] + 1
    assert layout.block_y >= rect[1] - 1
    assert layout.block_y + layout.block_height <= rect[3] + 1


def test_max_words_per_line_respected() -> None:
    words = estimate_word_timings("ONE TWO THREE FOUR FIVE SIX", 0.0, 3.0)
    lines = wrap_words(words, max_width=1200, font_size=40, max_lines=2, max_words_per_line=3)
    assert len(lines) == 2
    assert len(lines[0]) == 3
    assert len(lines[1]) == 3
