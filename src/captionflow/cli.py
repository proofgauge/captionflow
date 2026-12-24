"""Command-line interface for captionflow."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .exporter import export_auto
from .models import RenderConfig, SafeZone
from .parsers import load_captions
from .renderer import render_frame
from .styles import list_styles, parse_color


def _parse_speaker_colors(items: list[str] | None) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for raw in items or []:
        if "=" in raw:
            k, v = raw.split("=", 1)
            mapping[k.strip()] = v.strip()
    return mapping


def _build_render_config(args: argparse.Namespace) -> RenderConfig:
    bg = (0, 0, 0, 0)
    if getattr(args, "bg_color", None):
        bg = parse_color(args.bg_color, (0, 0, 0, 0))
    safe = SafeZone(
        left=getattr(args, "margin_x", 0.08),
        right=getattr(args, "margin_x", 0.08),
        top=getattr(args, "margin_y", 0.06),
        bottom=getattr(args, "margin_bottom", 0.08),
    )
    return RenderConfig(
        width=args.width,
        height=args.height,
        fps=getattr(args, "fps", 30.0),
        style=args.style,
        font_size=getattr(args, "font_size", None),
        font_family=getattr(args, "font_family", None),
        max_lines=getattr(args, "max_lines", 2),
        safe_zone=safe,
        speaker_colors=_parse_speaker_colors(getattr(args, "speaker_color", None)),
        accent_color=getattr(args, "accent", None),
        text_color=getattr(args, "text_color", None),
        background_color=bg,
        show_safe_zone=getattr(args, "show_safe_zone", False),
        supersample=getattr(args, "supersample", 2),
        position=getattr(args, "position", "bottom"),
    )


def _add_common_render_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--style", default="docu-clean", help="Caption style name")
    parser.add_argument("--width", type=int, default=1920, help="Frame width in pixels")
    parser.add_argument("--height", type=int, default=1080, help="Frame height in pixels")
    parser.add_argument("--font-size", type=int, default=None, help="Override font size in px")
    parser.add_argument("--font-family", default=None, help="Override font family or file path")
    parser.add_argument("--max-lines", type=int, default=2, help="Maximum lines per caption")
    parser.add_argument("--accent", default=None, help="Override accent color (#RRGGBB)")
    parser.add_argument("--text-color", default=None, help="Override base text color (#RRGGBB)")
    parser.add_argument("--bg-color", default=None, help="Solid background color (#RRGGBB)")
    parser.add_argument("--position", choices=["bottom", "center", "top"], default="bottom")
    parser.add_argument("--margin-x", type=float, default=0.08, help="Horizontal safe-zone fraction")
    parser.add_argument("--margin-y", type=float, default=0.06, help="Top safe-zone fraction")
    parser.add_argument("--margin-bottom", type=float, default=0.08, help="Bottom safe-zone fraction")
    parser.add_argument(
        "--speaker-color",
        action="append",
        help="Speaker color override in NAME=#RRGGBB form (repeatable)",
    )
    parser.add_argument("--show-safe-zone", action="store_true", help="Overlay safe-zone guide")
    parser.add_argument("--supersample", type=int, default=2, help="Supersampling factor (1-3)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="captionflow",
        description="Studio-grade kinetic subtitles and word-level highlighted captions.",
    )
    parser.add_argument("--version", action="version", version=f"captionflow {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # styles
    sub.add_parser("styles", help="List all built-in caption styles")

    # inspect
    p_inspect = sub.add_parser("inspect", help="Parse and inspect a caption file as JSON")
    p_inspect.add_argument("input", help="Path to .srt, .vtt, or .json file")

    # preview
    p_prev = sub.add_parser("preview", help="Render a single preview PNG frame at timestamp t")
    p_prev.add_argument("input", help="Path to .srt, .vtt, or .json file")
    p_prev.add_argument("-o", "--output", required=True, help="Output PNG path")
    p_prev.add_argument("-t", "--time", type=float, default=None, help="Timestamp in seconds")
    p_prev.add_argument("--background", default=None, help="Optional background image path")
    _add_common_render_args(p_prev)

    # render
    p_ren = sub.add_parser("render", help="Render full caption sequence (.gif, .webm, .mp4, or PNG dir)")
    p_ren.add_argument("input", help="Path to .srt, .vtt, or .json file")
    p_ren.add_argument("-o", "--output", required=True, help="Output file (.gif/.webm/.mp4) or directory")
    p_ren.add_argument("--fps", type=float, default=30.0, help="Frames per second")
    p_ren.add_argument("--start", type=float, default=0.0, help="Start timestamp in seconds")
    p_ren.add_argument("--end", type=float, default=None, help="End timestamp in seconds")
    p_ren.add_argument("--background", default=None, help="Background image or video for MP4 burn-in")
    _add_common_render_args(p_ren)

    # studio
    p_stu = sub.add_parser("studio", help="Launch local dark-mode Web UI")
    p_stu.add_argument("--host", default="127.0.0.1", help="Bind host")
    p_stu.add_argument("--port", type=int, default=8765, help="Bind port")
    p_stu.add_argument("--input", default=None, help="Optional initial caption file")

    # showcase
    p_show = sub.add_parser("showcase", help="Generate docs/proof-sheet.png and docs/demo.gif")
    p_show.add_argument("--output-dir", default="docs", help="Directory for proof-sheet.png and demo.gif")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "styles":
        for s in list_styles():
            print(f"{s.name:<22} [{s.category:<17}] ({s.default_aspect})  {s.description}")
        return 0

    if args.command == "inspect":
        track = load_captions(args.input)
        print(json.dumps(track.to_dict(), indent=2, ensure_ascii=False))
        return 0

    if args.command == "preview":
        track = load_captions(args.input)
        cfg = _build_render_config(args)
        t = args.time
        if t is None:
            t = (
                track.cues[0].start + track.cues[0].duration * 0.45
                if track.cues
                else 0.0
            )
        from PIL import Image

        bg = Image.open(args.background).convert("RGBA") if args.background else None
        img = render_frame(track, t, cfg, background=bg)
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        img.save(out, format="PNG")
        print(f"Saved preview frame ({cfg.width}x{cfg.height}) -> {out}")
        return 0

    if args.command == "render":
        track = load_captions(args.input)
        cfg = _build_render_config(args)
        res = export_auto(
            track,
            args.output,
            cfg,
            start=args.start,
            end=args.end,
            background=args.background,
        )
        if isinstance(res, list):
            print(f"Rendered {len(res)} PNG frames -> {args.output}")
        else:
            print(f"Rendered -> {res}")
        return 0

    if args.command == "studio":
        from .studio import run_studio

        run_studio(host=args.host, port=args.port, input_path=args.input)
        return 0

    if args.command == "showcase":
        from .showcase import generate_showcase

        proof_path, gif_path = generate_showcase(args.output_dir)
        print(f"Generated {proof_path} and {gif_path}")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
