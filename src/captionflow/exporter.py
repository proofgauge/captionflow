"""Exporters for PNG sequences, animated GIF, transparent WebM, and MP4 burn-in."""

from __future__ import annotations

import math
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

from PIL import Image

from .models import CaptionTrack, RenderConfig
from .renderer import render_frame

_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


def _require_ffmpeg() -> str:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError(
            "FFmpeg is required for video export (.webm / .mp4). Please install ffmpeg on PATH."
        )
    return ffmpeg


def iter_frames(
    track: CaptionTrack,
    config: RenderConfig,
    start: float = 0.0,
    end: float | None = None,
    background: Image.Image | None = None,
) -> Iterator[tuple[int, float, Image.Image]]:
    """Yield (frame_index, timestamp_sec, RGBA Image) across [start, end]."""
    total_end = track.duration if end is None else end
    duration = max(0.0, total_end - start)
    fps = max(1.0, float(config.fps))
    n_frames = max(1, int(math.ceil(duration * fps)))

    for idx in range(n_frames):
        t = start + idx / fps
        frame = render_frame(track, t, config, background=background)
        yield idx, t, frame


def export_png_sequence(
    track: CaptionTrack,
    output_dir: str | Path,
    config: RenderConfig,
    start: float = 0.0,
    end: float | None = None,
    background_image: str | Path | Image.Image | None = None,
    prefix: str = "frame_",
) -> list[Path]:
    """Render all frames to numbered RGBA PNG files in output_dir."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    bg = _load_bg_image(background_image)

    paths: list[Path] = []
    for idx, _, frame in iter_frames(track, config, start=start, end=end, background=bg):
        p = out / f"{prefix}{idx:05d}.png"
        frame.save(p, format="PNG")
        paths.append(p)
    return paths


def export_gif(
    track: CaptionTrack,
    output_path: str | Path,
    config: RenderConfig,
    start: float = 0.0,
    end: float | None = None,
    background_image: str | Path | Image.Image | None = None,
    loop: int = 0,
) -> Path:
    """Export an optimized animated GIF."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    bg = _load_bg_image(background_image)

    # GIF looks best with an opaque backdrop if none provided
    cfg = config
    if bg is None and cfg.background_color[3] == 0:
        cfg = RenderConfig(
            **{
                **cfg.__dict__,
                "background_color": (12, 16, 24, 255),
            }
        )

    frames: list[Image.Image] = []
    for _, _, frame in iter_frames(track, cfg, start=start, end=end, background=bg):
        rgb = frame.convert("RGB")
        quant = rgb.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG)
        frames.append(quant)

    if not frames:
        raise ValueError("No frames to export.")

    duration_ms = max(20, int(round(1000.0 / max(1.0, cfg.fps))))
    frames[0].save(
        out,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=duration_ms,
        loop=loop,
        optimize=True,
    )
    return out


def export_webm_alpha(
    track: CaptionTrack,
    output_path: str | Path,
    config: RenderConfig,
    start: float = 0.0,
    end: float | None = None,
    crf: int = 28,
) -> Path:
    """Export transparent-alpha VP9 WebM (yuva420p) for NLE overlay."""
    ffmpeg = _require_ffmpeg()
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    # Ensure transparent background for alpha WebM
    alpha_cfg = RenderConfig(**{**config.__dict__, "background_color": (0, 0, 0, 0)})
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-pix_fmt",
        "rgba",
        "-s",
        f"{alpha_cfg.width}x{alpha_cfg.height}",
        "-r",
        str(alpha_cfg.fps),
        "-i",
        "-",
        "-c:v",
        "libvpx-vp9",
        "-pix_fmt",
        "yuva420p",
        "-auto-alt-ref",
        "0",
        "-b:v",
        "0",
        "-crf",
        str(crf),
        "-deadline",
        "realtime",
        "-cpu-used",
        "4",
        str(out),
    ]

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    assert proc.stdin is not None
    try:
        for _, _, frame in iter_frames(track, alpha_cfg, start=start, end=end):
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
    except BrokenPipeError:
        pass

    stderr = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"FFmpeg WebM export failed (code {ret}): {stderr[-600:]}")
    return out


def export_mp4(
    track: CaptionTrack,
    output_path: str | Path,
    config: RenderConfig,
    start: float = 0.0,
    end: float | None = None,
    background: str | Path | Image.Image | None = None,
    crf: int = 18,
) -> Path:
    """Export H.264 MP4 (standalone or burned onto a background image/video)."""
    ffmpeg = _require_ffmpeg()
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    bg_video: Path | None = None
    bg_img: Image.Image | None = None
    if isinstance(background, (str, Path)):
        bp = Path(background)
        if bp.suffix.lower() in _VIDEO_EXTS:
            bg_video = bp
        else:
            bg_img = _load_bg_image(bp)
    elif isinstance(background, Image.Image):
        bg_img = background

    if bg_video is not None:
        # Burn transparent RGBA caption stream over background video via FFmpeg overlay
        overlay_cfg = RenderConfig(**{**config.__dict__, "background_color": (0, 0, 0, 0)})
        cmd = [
            ffmpeg,
            "-y",
            "-i",
            str(bg_video),
            "-f",
            "rawvideo",
            "-vcodec",
            "rawvideo",
            "-pix_fmt",
            "rgba",
            "-s",
            f"{overlay_cfg.width}x{overlay_cfg.height}",
            "-r",
            str(overlay_cfg.fps),
            "-i",
            "-",
            "-filter_complex",
            f"[0:v]scale={overlay_cfg.width}:{overlay_cfg.height}:force_original_aspect_ratio=decrease,"
            f"pad={overlay_cfg.width}:{overlay_cfg.height}:(ow-iw)/2:(oh-ih)/2[bg];"
            f"[bg][1:v]overlay=0:0:shortest=1[v]",
            "-map",
            "[v]",
            "-map",
            "0:a?",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            str(crf),
            "-preset",
            "fast",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(out),
        ]
        stream_cfg = overlay_cfg
        stream_bg = None
    else:
        stream_cfg = config
        if bg_img is None and stream_cfg.background_color[3] == 0:
            stream_cfg = RenderConfig(
                **{**stream_cfg.__dict__, "background_color": (12, 16, 24, 255)}
            )
        stream_bg = bg_img
        cmd = [
            ffmpeg,
            "-y",
            "-f",
            "rawvideo",
            "-vcodec",
            "rawvideo",
            "-pix_fmt",
            "rgba",
            "-s",
            f"{stream_cfg.width}x{stream_cfg.height}",
            "-r",
            str(stream_cfg.fps),
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            str(crf),
            "-preset",
            "fast",
            "-movflags",
            "+faststart",
            str(out),
        ]

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    assert proc.stdin is not None
    try:
        for _, _, frame in iter_frames(
            track, stream_cfg, start=start, end=end, background=stream_bg
        ):
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
    except BrokenPipeError:
        pass

    stderr = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"FFmpeg MP4 export failed (code {ret}): {stderr[-600:]}")
    return out


def export_auto(
    track: CaptionTrack,
    output_path: str | Path,
    config: RenderConfig,
    start: float = 0.0,
    end: float | None = None,
    background: str | Path | Image.Image | None = None,
) -> Path | list[Path]:
    """Dispatch export based on output extension (.gif, .webm, .mp4, .png, or directory)."""
    out = Path(output_path)
    ext = out.suffix.lower()
    if ext == ".gif":
        return export_gif(track, out, config, start=start, end=end, background_image=background)
    if ext == ".webm":
        return export_webm_alpha(track, out, config, start=start, end=end)
    if ext == ".mp4":
        return export_mp4(track, out, config, start=start, end=end, background=background)
    if ext == ".png":
        bg = _load_bg_image(background)
        t = start if start > 0 else (track.cues[0].start + track.cues[0].duration * 0.45 if track.cues else 0.0)
        frame = render_frame(track, t, config, background=bg)
        out.parent.mkdir(parents=True, exist_ok=True)
        frame.save(out, format="PNG")
        return out
    return export_png_sequence(track, out, config, start=start, end=end, background_image=background)


def _load_bg_image(src: str | Path | Image.Image | None) -> Image.Image | None:
    if src is None:
        return None
    if isinstance(src, Image.Image):
        return src
    p = Path(src)
    if p.suffix.lower() in _IMAGE_EXTS and p.exists():
        return Image.open(p).convert("RGBA")
    return None
