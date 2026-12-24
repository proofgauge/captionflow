"""Tests for all 6 built-in caption styles and renderer behavior."""

from __future__ import annotations

import numpy as np
import pytest

from captionflow.models import RenderConfig
from captionflow.parsers import parse_srt
from captionflow.renderer import render_frame
from captionflow.styles import STYLES, get_style, list_styles, resolve_speaker_color


@pytest.mark.parametrize("style_name", list(STYLES.keys()))
def test_all_six_styles_render_non_empty_rgba(style_name: str) -> None:
    srt = "1\n00:00:00,000 --> 00:00:03,000\n[HOST] Studio grade kinetic captions in Python.\n"
    track = parse_srt(srt)
    w, h = (540, 960) if style_name == "shorts-bold" else (640, 360)
    cfg = RenderConfig(width=w, height=h, style=style_name, supersample=1)
    img = render_frame(track, 1.4, cfg)
    assert img.mode == "RGBA"
    assert img.size == (w, h)
    arr = np.asarray(img)
    # Must have both transparent background pixels and opaque caption pixels
    assert int(arr[:, :, 3].max()) > 200
    assert int(arr[:, :, 3].min()) == 0


def test_karaoke_sweep_changes_across_time() -> None:
    srt = "1\n00:00:00,000 --> 00:00:02,000\nSmooth horizontal sweep\n"
    track = parse_srt(srt)
    cfg = RenderConfig(width=640, height=360, style="karaoke-sweep", supersample=1)
    f0 = np.asarray(render_frame(track, 0.25, cfg))
    f1 = np.asarray(render_frame(track, 1.50, cfg))
    assert not np.array_equal(f0, f1)


def test_typewriter_archival_reveals_progressively() -> None:
    srt = "1\n00:00:00,000 --> 00:00:03,000\n[ARCHIVE] Classified record forty two.\n"
    track = parse_srt(srt)
    cfg = RenderConfig(width=640, height=360, style="typewriter-archival", supersample=1)
    early = np.asarray(render_frame(track, 0.3, cfg))
    late = np.asarray(render_frame(track, 2.7, cfg))
    assert not np.array_equal(early, late)


def test_cjk_renders_without_error() -> None:
    srt = "1\n00:00:00,000 --> 00:00:03,000\n[語り手] 古代の写本は静かに真実を語る。\n"
    track = parse_srt(srt)
    cfg = RenderConfig(width=640, height=360, style="speaker-badge", supersample=1)
    img = render_frame(track, 1.2, cfg)
    arr = np.asarray(img)
    assert int(arr[:, :, 3].max()) > 200


def test_empty_frame_outside_cue_window() -> None:
    srt = "1\n00:00:01,000 --> 00:00:02,000\nHello\n"
    track = parse_srt(srt)
    cfg = RenderConfig(width=320, height=180, style="docu-clean", supersample=1)
    img = render_frame(track, 0.2, cfg)
    assert int(np.asarray(img)[:, :, 3].max()) == 0


def test_speaker_color_map_and_style_lookup() -> None:
    assert len(list_styles()) >= 6
    assert get_style("docu-clean").name == "docu-clean"
    with pytest.raises(ValueError):
        get_style("nonexistent-style")
    c = resolve_speaker_color("Dr. Vance", {"dr. vance": "#FF5500"})
    assert c == (255, 85, 0, 255)
    # Deterministic fallback
    assert resolve_speaker_color("Alice") == resolve_speaker_color("alice")
