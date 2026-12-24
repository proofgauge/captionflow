"""Tests for PNG sequence, GIF, transparent WebM, and MP4 exporters."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from captionflow.exporter import (
    export_auto,
    export_gif,
    export_mp4,
    export_png_sequence,
    export_webm_alpha,
)
from captionflow.models import RenderConfig
from captionflow.parsers import parse_srt

SAMPLE_SRT = "1\n00:00:00,000 --> 00:00:00,600\nKinetic captions test.\n"


def test_export_png_sequence(tmp_path: Path) -> None:
    track = parse_srt(SAMPLE_SRT)
    cfg = RenderConfig(width=320, height=180, fps=5.0, style="docu-clean", supersample=1)
    paths = export_png_sequence(track, tmp_path / "frames", cfg)
    assert len(paths) == 3
    assert all(p.exists() for p in paths)
    img = Image.open(paths[1])
    assert img.mode == "RGBA"
    assert img.size == (320, 180)


def test_export_gif(tmp_path: Path) -> None:
    track = parse_srt(SAMPLE_SRT)
    cfg = RenderConfig(width=320, height=180, fps=5.0, style="word-pop", supersample=1)
    out = export_gif(track, tmp_path / "out.gif", cfg)
    assert out.exists() and out.stat().st_size > 200
    img = Image.open(out)
    assert img.format == "GIF"
    assert getattr(img, "n_frames", 1) == 3


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_export_webm_alpha(tmp_path: Path) -> None:
    track = parse_srt(SAMPLE_SRT)
    cfg = RenderConfig(width=320, height=180, fps=5.0, style="karaoke-sweep", supersample=1)
    out = export_webm_alpha(track, tmp_path / "overlay.webm", cfg)
    assert out.exists() and out.stat().st_size > 200
    if shutil.which("ffprobe"):
        probe = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=codec_name,pix_fmt",
                "-of",
                "default=noprint_wrappers=1",
                str(out),
            ],
            text=True,
        )
        assert "vp9" in probe


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_export_mp4_standalone_and_burnin_image(tmp_path: Path) -> None:
    track = parse_srt(SAMPLE_SRT)
    cfg = RenderConfig(width=320, height=180, fps=5.0, style="speaker-badge", supersample=1)
    mp4_a = export_mp4(track, tmp_path / "standalone.mp4", cfg)
    assert mp4_a.exists() and mp4_a.stat().st_size > 500

    bg_img = tmp_path / "bg.png"
    Image.new("RGB", (320, 180), (24, 48, 72)).save(bg_img)
    mp4_b = export_auto(track, tmp_path / "burnin.mp4", cfg, background=bg_img)
    assert isinstance(mp4_b, Path)
    assert mp4_b.exists() and mp4_b.stat().st_size > 500
