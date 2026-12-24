"""Generate museum-grade docs/proof-sheet.png and docs/demo.gif."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .fonts import load_font
from .models import RenderConfig
from .parsers import parse_srt
from .renderer import render_frame
from .styles import get_style


def _make_cinema_backdrop(
    width: int,
    height: int,
    palette: tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]],
    seed: int = 1,
    horizon: float = 0.56,
    grain_sigma: float = 1.8,
) -> Image.Image:
    """Create a rich, moody procedural documentary/cinema frame backdrop."""
    rng = np.random.default_rng(seed)
    yy = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]

    c_top = np.array(palette[0], dtype=np.float32)
    c_mid = np.array(palette[1], dtype=np.float32)
    c_bot = np.array(palette[2], dtype=np.float32)

    # Smooth 3-stop atmospheric gradient
    w_top = np.clip(1.0 - yy / max(0.01, horizon), 0.0, 1.0)
    w_bot = np.clip((yy - horizon) / max(0.01, 1.0 - horizon), 0.0, 1.0)
    w_mid = 1.0 - w_top - w_bot

    img = (
        w_top[:, :, None] * c_top[None, None, :]
        + w_mid[:, :, None] * c_mid[None, None, :]
        + w_bot[:, :, None] * c_bot[None, None, :]
    )

    # Subtle key-light bloom (off-center cinematic lighting)
    lx = 0.28 + 0.44 * ((seed * 37) % 10) / 10.0
    ly = 0.26 + 0.22 * ((seed * 53) % 10) / 10.0
    dist2 = ((xx - lx) * 1.2) ** 2 + ((yy - ly) * 1.6) ** 2
    glow = np.exp(-dist2 * 5.5) * 34.0
    img = img + glow[:, :, None] * np.array([1.0, 0.92, 0.82], dtype=np.float32)

    # Subtle architectural / landscape silhouette bands near horizon
    ridge = (
        horizon
        + 0.032 * np.sin(xx * (2.6 + (seed % 3) * 0.5) + seed)
        + 0.014 * np.sin(xx * (5.4 + (seed % 4) * 0.4) + seed * 1.7)
    )
    sil_mask = (yy > ridge).astype(np.float32)
    img = img * (1.0 - 0.28 * sil_mask[:, :, None])

    # Soft vignette & subtle 35mm film grain
    vx = (xx - 0.5) * 2.0
    vy = (yy - 0.5) * 2.0
    vig = 1.0 - 0.38 * np.clip(vx * vx + vy * vy, 0.0, 1.4)
    img *= vig[:, :, None]

    if grain_sigma > 0:
        grain = rng.normal(0.0, grain_sigma, size=(height, width, 1)).astype(np.float32)
        img = img + grain
    img = np.clip(img, 0, 255).astype(np.uint8)

    base = Image.fromarray(img, mode="RGB").convert("RGBA")

    # Add subtle out-of-focus bokeh orbs for depth
    bokeh = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bokeh)
    for _ in range(7):
        bx = float(rng.uniform(0.08, 0.92) * width)
        by = float(rng.uniform(0.10, 0.55) * height)
        br = float(rng.uniform(0.025, 0.075) * min(width, height))
        ba = int(rng.integers(14, 34))
        bd.ellipse([bx - br, by - br, bx + br, by + br], fill=(255, 240, 210, ba))
    bokeh = bokeh.filter(ImageFilter.GaussianBlur(radius=max(6, width // 45)))
    base.alpha_composite(bokeh)
    return base


def generate_proof_sheet(output_path: str | Path) -> Path:
    """Generate a high-resolution 6-panel museum-grade proof sheet."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    sheet_w, sheet_h = 2280, 1340
    sheet = Image.new("RGBA", (sheet_w, sheet_h), (10, 13, 20, 255))

    # Subtle radial studio backdrop on sheet
    yy = np.linspace(0.0, 1.0, sheet_h, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, sheet_w, dtype=np.float32)[None, :]
    d2 = (xx - 0.5) ** 2 + (yy - 0.15) ** 2
    glow = np.exp(-d2 * 3.5) * 20.0
    bg_arr = np.zeros((sheet_h, sheet_w, 4), dtype=np.float32)
    bg_arr[:, :, 0] = 10.0 + glow * 0.6
    bg_arr[:, :, 1] = 13.0 + glow * 0.85
    bg_arr[:, :, 2] = 20.0 + glow * 1.25
    bg_arr[:, :, 3] = 255.0
    sheet = Image.fromarray(np.clip(bg_arr, 0, 255).astype(np.uint8), mode="RGBA")

    draw = ImageDraw.Draw(sheet)

    # Top Masthead
    margin_x = 64
    title_font = load_font(42, role="display", weight=800)
    sub_font = load_font(20, role="sans", weight=500)
    badge_font = load_font(15, role="mono", weight=600)
    card_title_font = load_font(21, role="sans", weight=700)
    card_meta_font = load_font(14, role="mono", weight=500)

    draw.text((margin_x, 38), "CAPTIONFLOW", font=title_font, fill=(246, 249, 255, 255))
    title_w = float(draw.textlength("CAPTIONFLOW", font=title_font))
    draw.text(
        (margin_x + title_w + 26, 54),
        "v1.0.0  //  STUDIO KINETIC SUBTITLE & WORD-LEVEL HIGHLIGHT RENDERER",
        font=sub_font,
        fill=(148, 163, 184, 255),
    )

    # Feature pills top-right
    pills = ["SRT / VTT / JSON", "LATIN + CJK", "VP9 ALPHA", "CPU-ONLY"]
    px = sheet_w - margin_x
    for label in reversed(pills):
        tw = float(draw.textlength(label, font=badge_font))
        pw = tw + 26
        px -= pw
        draw.rounded_rectangle(
            [px, 46, px + pw, 78],
            radius=16,
            fill=(22, 30, 46, 255),
            outline=(56, 189, 248, 110),
            width=1,
        )
        draw.text((px + 13, 53), label, font=badge_font, fill=(186, 230, 253, 255))
        px -= 12

    draw.line([(margin_x, 106), (sheet_w - margin_x, 106)], fill=(38, 48, 68, 255), width=1)

    # 6 panels in 2x3 grid
    panels = [
        (
            "01",
            "docu-clean",
            "16:9",
            "1\n00:00:00,000 --> 00:00:03,800\nBeneath three meters of volcanic ash, the scrolls survived intact.\n",
            1.42,
            ((24, 34, 52), (56, 48, 44), (16, 18, 24)),
            11,
            {},
        ),
        (
            "02",
            "word-pop",
            "16:9",
            "1\n00:00:00,000 --> 00:00:03,200\nThis single mechanism changed maritime navigation forever.\n",
            1.70,
            ((16, 36, 60), (26, 64, 88), (12, 20, 32)),
            22,
            {},
        ),
        (
            "03",
            "karaoke-sweep",
            "16:9",
            "1\n00:00:00,000 --> 00:00:03,400\n古代の写本は千年を超えて語りかける。\n",
            1.65,
            ((34, 24, 46), (78, 44, 58), (18, 14, 24)),
            33,
            {},
        ),
        (
            "04",
            "typewriter-archival",
            "16:9",
            "1\n00:00:00,000 --> 00:00:04,200\n[ARCHIVE 1947] Fragment 4Q175 catalogued at Qumran Cave Four.\n",
            2.95,
            ((28, 24, 20), (54, 44, 32), (18, 16, 14)),
            44,
            {},
        ),
        (
            "05",
            "speaker-badge",
            "16:9",
            "1\n00:00:00,000 --> 00:00:03,800\n[DR. ELENA VANCE] Notice how the ink density shifts along the margin.\n",
            2.05,
            ((18, 30, 42), (38, 56, 66), (14, 20, 26)),
            55,
            {"DR. ELENA VANCE": "#0EA5E9"},
        ),
        (
            "06",
            "shorts-bold",
            "9:16",
            "1\n00:00:00,000 --> 00:00:02,800\nWAIT UNTIL YOU SEE THIS REVEAL!\n",
            1.35,
            ((28, 22, 52), (82, 36, 66), (16, 12, 28)),
            66,
            {},
        ),
    ]

    cols = 3
    gap_x = 34
    gap_y = 34
    top_y = 132
    card_w = (sheet_w - 2 * margin_x - (cols - 1) * gap_x) // cols
    card_h = 556
    header_h = 54

    for idx, (num, style_name, aspect, srt_text, t_sample, pal, seed, sp_colors) in enumerate(panels):
        row = idx // cols
        col = idx % cols
        cx = margin_x + col * (card_w + gap_x)
        cy = top_y + row * (card_h + gap_y)

        spec = get_style(style_name)
        # Card shell
        draw.rounded_rectangle(
            [cx, cy, cx + card_w, cy + card_h],
            radius=16,
            fill=(16, 21, 32, 255),
            outline=(40, 52, 74, 255),
            width=2,
        )

        # Card header
        draw.text((cx + 20, cy + 15), f"{num} // {spec.name}", font=card_title_font, fill=(241, 245, 249, 255))
        cat_txt = f"{spec.category.upper()}  ({aspect})"
        cat_w = float(draw.textlength(cat_txt, font=card_meta_font))
        draw.text((cx + card_w - 20 - cat_w, cy + 19), cat_txt, font=card_meta_font, fill=(148, 163, 184, 255))

        # Inner frame area
        inner_x = cx + 16
        inner_y = cy + header_h
        inner_w = card_w - 32
        inner_h = card_h - header_h - 62

        track = parse_srt(srt_text)

        if aspect == "9:16":
            # Render an authentic 9:16 vertical phone frame centered inside the card
            frame_h = inner_h - 12
            frame_w = int(round(frame_h * 9 / 16))
            bg = _make_cinema_backdrop(frame_w, frame_h, pal, seed=seed)
            cfg = RenderConfig(
                width=frame_w,
                height=frame_h,
                style=style_name,
                supersample=2,
                position="center",
                vertical_offset=0.14,
            )
            rendered = render_frame(track, t_sample, cfg, background=bg)
            # Subtle stage behind phone frame
            draw.rounded_rectangle(
                [inner_x, inner_y, inner_x + inner_w, inner_y + inner_h],
                radius=10,
                fill=(10, 13, 20, 255),
                outline=(30, 41, 59, 255),
                width=1,
            )
            px0 = inner_x + (inner_w - frame_w) // 2
            py0 = inner_y + (inner_h - frame_h) // 2
            sheet.paste(rendered, (px0, py0))
            draw.rounded_rectangle(
                [px0 - 2, py0 - 2, px0 + frame_w + 2, py0 + frame_h + 2],
                radius=14,
                outline=(100, 116, 139, 160),
                width=2,
            )
        else:
            # Render crisp 16:9 widescreen frame
            frame_w = inner_w
            frame_h = int(round(frame_w * 9 / 16))
            if frame_h > inner_h:
                frame_h = inner_h
                frame_w = int(round(frame_h * 16 / 9))
            bg = _make_cinema_backdrop(frame_w, frame_h, pal, seed=seed)
            cfg = RenderConfig(
                width=frame_w,
                height=frame_h,
                style=style_name,
                speaker_colors=sp_colors,
                supersample=2,
            )
            rendered = render_frame(track, t_sample, cfg, background=bg)
            px0 = inner_x + (inner_w - frame_w) // 2
            py0 = inner_y + (inner_h - frame_h) // 2
            sheet.paste(rendered, (px0, py0))
            draw.rectangle(
                [px0, py0, px0 + frame_w, py0 + frame_h],
                outline=(51, 65, 85, 180),
                width=1,
            )

        # Short caption description at bottom of card
        desc_font = load_font(14, role="sans", weight=400)
        desc = spec.description
        if len(desc) > 84:
            desc = desc[:81].rstrip() + "..."
        draw.text((cx + 20, cy + card_h - 40), desc, font=desc_font, fill=(148, 163, 184, 235))

    # Footer
    footer_font = load_font(14, role="mono", weight=500)
    draw.text(
        (margin_x, sheet_h - 34),
        "proofgauge/captionflow  •  MIT License  •  PNG / GIF / Transparent VP9 WebM / MP4 Burn-in / Local Studio UI",
        font=footer_font,
        fill=(100, 116, 139, 255),
    )

    sheet.convert("RGB").save(out, format="PNG", optimize=True)
    return out


def generate_demo_gif(output_path: str | Path) -> Path:
    """Generate a smooth animated docs/demo.gif showcasing live word-level highlighting."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    w, h = 760, 428
    fps = 14.0
    bg_a = _make_cinema_backdrop(w, h, ((16, 36, 62), (28, 66, 92), (10, 18, 30)), seed=22, grain_sigma=0.0)
    bg_b = _make_cinema_backdrop(w, h, ((32, 22, 48), (74, 42, 60), (16, 14, 24)), seed=33, grain_sigma=0.0)

    srt_a = (
        "1\n00:00:00,000 --> 00:00:02,400\n"
        "Every single word lights up in sync with speech.\n"
    )
    srt_b = (
        "1\n00:00:00,000 --> 00:00:02,400\n"
        "Smooth horizontal sweep for documentaries & shorts.\n"
    )
    track_a = parse_srt(srt_a)
    track_b = parse_srt(srt_b)

    badge_font = load_font(14, role="mono", weight=600)
    frames: list[Image.Image] = []

    segments = [
        ("word-pop", track_a, bg_a, "STYLE: word-pop"),
        ("karaoke-sweep", track_b, bg_b, "STYLE: karaoke-sweep"),
    ]

    for style_name, track, bg, tag in segments:
        cfg = RenderConfig(width=w, height=h, fps=fps, style=style_name, supersample=2, fade_in=0.10, fade_out=0.10)
        n = int(math.ceil(track.duration * fps))
        for i in range(n):
            t = i / fps
            frame = render_frame(track, t, cfg, background=bg)
            d = ImageDraw.Draw(frame)
            tw = float(d.textlength(tag, font=badge_font))
            d.rounded_rectangle(
                [20, 18, 44 + tw, 46],
                radius=14,
                fill=(10, 14, 22, 200),
                outline=(56, 189, 248, 130),
                width=1,
            )
            d.text((32, 24), tag, font=badge_font, fill=(224, 242, 254, 255))
            rgb = frame.convert("RGB")
            q = rgb.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
            frames.append(q)

    duration_ms = int(round(1000.0 / fps))
    frames[0].save(
        out,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=duration_ms,
        loop=0,
        optimize=True,
    )
    return out


def generate_showcase(output_dir: str | Path = "docs") -> tuple[Path, Path]:
    """Generate both proof-sheet.png and demo.gif inside output_dir."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    proof = generate_proof_sheet(out_dir / "proof-sheet.png")
    gif = generate_demo_gif(out_dir / "demo.gif")
    return proof, gif
