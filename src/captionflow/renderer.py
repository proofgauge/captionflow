"""High-DPI RGBA frame renderer for all 6 studio caption styles."""

from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .fonts import load_font, pick_font_for_text
from .layout import CaptionLayout, layout_caption
from .models import CaptionCue, CaptionTrack, RenderConfig, StyleSpec
from .parsers import format_timestamp
from .styles import get_style, parse_color, resolve_speaker_color


def _ease_out_back(x: float) -> float:
    x = max(0.0, min(1.0, x))
    c1 = 1.70158
    c3 = c1 + 1.0
    return 1.0 + c3 * ((x - 1.0) ** 3) + c1 * ((x - 1.0) ** 2)


def _ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def _scale_alpha(color: tuple[int, int, int, int], factor: float) -> tuple[int, int, int, int]:
    return (color[0], color[1], color[2], max(0, min(255, int(round(color[3] * factor)))))


def _blend_color(
    c0: tuple[int, int, int, int],
    c1: tuple[int, int, int, int],
    t: float,
) -> tuple[int, int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(round(c0[0] + (c1[0] - c0[0]) * t)),
        int(round(c0[1] + (c1[1] - c0[1]) * t)),
        int(round(c0[2] + (c1[2] - c0[2]) * t)),
        int(round(c0[3] + (c1[3] - c0[3]) * t)),
    )


def _cue_opacity(cue: CaptionCue, t: float, fade_in: float, fade_out: float) -> float:
    if not cue.active_at(t):
        return 0.0
    alpha = 1.0
    if fade_in > 0.0:
        alpha = min(alpha, (t - cue.start) / fade_in)
    if fade_out > 0.0:
        alpha = min(alpha, (cue.end - t) / fade_out)
    return max(0.0, min(1.0, alpha))


def _draw_soft_shadow_box(
    canvas: Image.Image,
    rect: tuple[float, float, float, float],
    radius: float,
    fill: tuple[int, int, int, int],
    shadow_alpha: int = 110,
    blur: float = 14.0,
    offset_y: float = 5.0,
    border: tuple[int, int, int, int] | None = None,
    border_width: int = 1,
) -> None:
    """Draw a rounded panel with a soft Gaussian drop shadow."""
    x0, y0, x1, y1 = rect
    pad = int(math.ceil(blur * 2.5 + abs(offset_y) + 4))
    w = max(4, int(math.ceil(x1 - x0)) + 2 * pad)
    h = max(4, int(math.ceil(y1 - y0)) + 2 * pad)

    if shadow_alpha > 0 and blur > 0:
        shadow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(shadow_layer)
        sd.rounded_rectangle(
            [pad, pad + offset_y, pad + (x1 - x0), pad + (y1 - y0) + offset_y],
            radius=radius,
            fill=(0, 0, 0, shadow_alpha),
        )
        shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=blur))
        canvas.alpha_composite(shadow_layer, (int(round(x0)) - pad, int(round(y0)) - pad))

    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle(
        [x0, y0, x1, y1],
        radius=radius,
        fill=fill,
        outline=border if border else None,
        width=border_width if border else 0,
    )


def _draw_text_with_shadow(
    canvas: Image.Image,
    x: float,
    y: float,
    text: str,
    font,
    fill: tuple[int, int, int, int],
    stroke_width: int = 0,
    stroke_fill: tuple[int, int, int, int] = (0, 0, 0, 220),
    shadow_color: tuple[int, int, int, int] = (0, 0, 0, 180),
    shadow_offset: tuple[float, float] = (0.0, 3.0),
    shadow_blur: float = 4.0,
) -> None:
    """Draw anti-aliased text with optional blurred drop shadow and crisp outline."""
    if not text:
        return
    if shadow_color[3] > 0:
        if shadow_blur > 0.5:
            dummy = ImageDraw.Draw(canvas)
            bbox = dummy.textbbox((0, 0), text, font=font, stroke_width=stroke_width)
            pad = int(math.ceil(shadow_blur * 2.5 + stroke_width + 4))
            pw = max(4, (bbox[2] - bbox[0]) + 2 * pad)
            ph = max(4, (bbox[3] - bbox[1]) + 2 * pad)
            patch = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
            pd = ImageDraw.Draw(patch)
            pd.text(
                (pad - bbox[0], pad - bbox[1]),
                text,
                font=font,
                fill=shadow_color,
                stroke_width=stroke_width,
                stroke_fill=shadow_color if stroke_width > 0 else None,
            )
            patch = patch.filter(ImageFilter.GaussianBlur(radius=shadow_blur))
            px = int(round(x + shadow_offset[0] + bbox[0] - pad))
            py = int(round(y + shadow_offset[1] + bbox[1] - pad))
            canvas.alpha_composite(patch, (px, py))
        else:
            d = ImageDraw.Draw(canvas)
            d.text(
                (x + shadow_offset[0], y + shadow_offset[1]),
                text,
                font=font,
                fill=shadow_color,
                stroke_width=stroke_width,
                stroke_fill=shadow_color if stroke_width > 0 else None,
            )

    draw = ImageDraw.Draw(canvas)
    draw.text(
        (x, y),
        text,
        font=font,
        fill=fill,
        stroke_width=stroke_width,
        stroke_fill=stroke_fill if stroke_width > 0 else None,
    )


def _active_word_index(cue: CaptionCue, t: float) -> int:
    """Return index of currently active word, or last spoken word."""
    active = -1
    for i, w in enumerate(cue.words):
        if w.start <= t < w.end:
            return i
        if t >= w.end:
            active = i
    return active


def _render_docu_clean(
    canvas: Image.Image,
    cue: CaptionCue,
    layout: CaptionLayout,
    spec: StyleSpec,
    t: float,
    ss: int,
    font_size: int,
    accent: tuple[int, int, int, int],
    base_color: tuple[int, int, int, int],
) -> None:
    if not layout.lines:
        return

    pad_x = font_size * 0.55
    pad_y = font_size * 0.30
    radius = font_size * 0.24

    panel_rect = (
        layout.block_x - pad_x,
        layout.block_y - pad_y,
        layout.block_x + layout.block_width + pad_x,
        layout.block_y + layout.block_height + pad_y,
    )
    _draw_soft_shadow_box(
        canvas,
        panel_rect,
        radius=radius,
        fill=spec.panel_color,
        shadow_alpha=95,
        blur=font_size * 0.35,
        offset_y=font_size * 0.12,
        border=(255, 255, 255, 26),
        border_width=max(1, ss),
    )

    stroke_w = max(1, int(round(font_size * spec.stroke_ratio)))
    active_idx = _active_word_index(cue, t)

    for ln in layout.lines:
        for pw in ln.words:
            is_active = pw.word_index == active_idx and pw.word.start <= t < pw.word.end
            if is_active:
                fill = spec.active_text_color
                prog = _ease_out_cubic(pw.word.progress_at(t))
                ul_y = pw.y + pw.ascent + pw.descent * 0.42
                ul_h = max(2, int(round(font_size * 0.055)))
                draw = ImageDraw.Draw(canvas)
                draw.rounded_rectangle(
                    [pw.x, ul_y, pw.x + pw.width * max(0.25, prog), ul_y + ul_h],
                    radius=ul_h * 0.5,
                    fill=_scale_alpha(accent, 0.92),
                )
            elif t >= pw.word.end:
                fill = _blend_color(base_color, spec.active_text_color, 0.45)
            else:
                fill = _scale_alpha(base_color, 0.84)

            _draw_text_with_shadow(
                canvas,
                pw.x,
                pw.y,
                pw.display_text,
                pw.font,
                fill=fill,
                stroke_width=stroke_w,
                stroke_fill=spec.stroke_color,
                shadow_color=spec.shadow_color,
                shadow_offset=(0.0, font_size * 0.06),
                shadow_blur=font_size * 0.10,
            )


def _render_word_pop(
    canvas: Image.Image,
    cue: CaptionCue,
    layout: CaptionLayout,
    spec: StyleSpec,
    t: float,
    ss: int,
    font_size: int,
    accent: tuple[int, int, int, int],
    base_color: tuple[int, int, int, int],
    font_family: str | None,
) -> None:
    if not layout.lines:
        return

    stroke_w = max(2, int(round(font_size * spec.stroke_ratio)))
    active_idx = _active_word_index(cue, t)

    for ln in layout.lines:
        for pw in ln.words:
            if pw.word_index == active_idx and pw.word.start <= t < pw.word.end:
                prog = pw.word.progress_at(t)
                pop = _ease_out_back(min(1.0, prog * 3.5))
                scale = 1.0 + 0.055 * pop
                px_pad = font_size * 0.21 * scale
                py_pad = font_size * 0.12 * scale
                cx = pw.x + pw.width * 0.5
                cy = pw.y + pw.height * 0.5
                hw = (pw.width * 0.5) * scale + px_pad
                hh = (pw.height * 0.5) * scale + py_pad
                pill_rect = (cx - hw, cy - hh, cx + hw, cy + hh)
                _draw_soft_shadow_box(
                    canvas,
                    pill_rect,
                    radius=font_size * 0.28,
                    fill=accent,
                    shadow_alpha=150,
                    blur=font_size * 0.22,
                    offset_y=font_size * 0.09,
                    border=(255, 255, 255, 65),
                    border_width=max(1, ss),
                )

    for ln in layout.lines:
        for pw in ln.words:
            is_active = pw.word_index == active_idx and pw.word.start <= t < pw.word.end
            if is_active:
                prog = pw.word.progress_at(t)
                pop = _ease_out_back(min(1.0, prog * 3.5))
                scale = 1.0 + 0.055 * pop
                pop_size = int(round(font_size * scale))
                pop_font = pick_font_for_text(
                    pw.display_text,
                    pop_size,
                    role=spec.font_role,
                    weight=spec.font_weight,
                    family=font_family,
                )
                dummy = ImageDraw.Draw(canvas)
                new_w = float(dummy.textlength(pw.display_text, font=pop_font))
                try:
                    asc, desc = pop_font.getmetrics()
                    new_h = float(asc + desc)
                except AttributeError:
                    new_h = pw.height * scale
                nx = pw.x + (pw.width - new_w) * 0.5
                ny = pw.y + (pw.height - new_h) * 0.5
                _draw_text_with_shadow(
                    canvas,
                    nx,
                    ny,
                    pw.display_text,
                    pop_font,
                    fill=spec.active_text_color,
                    stroke_width=max(1, int(round(stroke_w * 0.55))),
                    stroke_fill=(10, 14, 24, 200),
                    shadow_color=(0, 0, 0, 140),
                    shadow_offset=(0.0, font_size * 0.05),
                    shadow_blur=font_size * 0.06,
                )
            else:
                _draw_text_with_shadow(
                    canvas,
                    pw.x,
                    pw.y,
                    pw.display_text,
                    pw.font,
                    fill=base_color,
                    stroke_width=stroke_w,
                    stroke_fill=spec.stroke_color,
                    shadow_color=spec.shadow_color,
                    shadow_offset=(0.0, font_size * 0.08),
                    shadow_blur=font_size * 0.12,
                )


def _render_karaoke_sweep(
    canvas: Image.Image,
    cue: CaptionCue,
    layout: CaptionLayout,
    spec: StyleSpec,
    t: float,
    ss: int,
    font_size: int,
    accent: tuple[int, int, int, int],
    base_color: tuple[int, int, int, int],
) -> None:
    if not layout.lines:
        return

    pad_x = font_size * 0.65
    pad_y = font_size * 0.36
    panel_rect = (
        layout.block_x - pad_x,
        layout.block_y - pad_y,
        layout.block_x + layout.block_width + pad_x,
        layout.block_y + layout.block_height + pad_y,
    )
    _draw_soft_shadow_box(
        canvas,
        panel_rect,
        radius=font_size * 0.34,
        fill=spec.panel_color,
        shadow_alpha=140,
        blur=font_size * 0.30,
        offset_y=font_size * 0.12,
        border=(255, 255, 255, 42),
        border_width=max(1, ss),
    )

    stroke_w = max(1, int(round(font_size * spec.stroke_ratio)))

    fill_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    mask_layer = Image.new("L", canvas.size, 0)
    mask_draw = ImageDraw.Draw(mask_layer)

    for ln in layout.lines:
        for pw in ln.words:
            _draw_text_with_shadow(
                canvas,
                pw.x,
                pw.y,
                pw.display_text,
                pw.font,
                fill=base_color,
                stroke_width=stroke_w,
                stroke_fill=spec.stroke_color,
                shadow_color=(0, 0, 0, 120),
                shadow_offset=(0.0, font_size * 0.05),
                shadow_blur=font_size * 0.06,
            )

            prog = pw.word.progress_at(t)
            if prog > 0.0:
                _draw_text_with_shadow(
                    fill_layer,
                    pw.x,
                    pw.y,
                    pw.display_text,
                    pw.font,
                    fill=accent,
                    stroke_width=stroke_w,
                    stroke_fill=spec.stroke_color,
                    shadow_color=(0, 0, 0, 0),
                )
                clip_x1 = pw.x + pw.width * prog
                m_pad = stroke_w + 4
                mask_draw.rectangle(
                    [
                        int(math.floor(pw.x - m_pad)),
                        int(math.floor(pw.y - m_pad)),
                        int(math.ceil(clip_x1)),
                        int(math.ceil(pw.y + pw.height + m_pad)),
                    ],
                    fill=255,
                )

    clipped = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    clipped.paste(fill_layer, (0, 0), mask_layer)
    canvas.alpha_composite(clipped)


def _render_typewriter_archival(
    canvas: Image.Image,
    cue: CaptionCue,
    layout: CaptionLayout,
    spec: StyleSpec,
    t: float,
    ss: int,
    font_size: int,
    accent: tuple[int, int, int, int],
    base_color: tuple[int, int, int, int],
    font_family: str | None,
) -> None:
    if not layout.lines:
        return

    pad_x = font_size * 0.85
    pad_y = font_size * 0.50
    header_h = font_size * 1.10
    rule_w = max(4, int(round(font_size * 0.14)))

    panel_x0 = layout.block_x - pad_x
    panel_y0 = layout.block_y - pad_y - header_h
    panel_x1 = layout.block_x + layout.block_width + pad_x
    panel_y1 = layout.block_y + layout.block_height + pad_y

    _draw_soft_shadow_box(
        canvas,
        (panel_x0, panel_y0, panel_x1, panel_y1),
        radius=font_size * 0.14,
        fill=spec.panel_color,
        shadow_alpha=155,
        blur=font_size * 0.32,
        offset_y=font_size * 0.14,
        border=(255, 255, 255, 34),
        border_width=max(1, ss),
    )

    draw = ImageDraw.Draw(canvas)
    draw.rectangle(
        [panel_x0, panel_y0 + font_size * 0.12, panel_x0 + rule_w, panel_y1 - font_size * 0.12],
        fill=accent,
    )

    header_font = load_font(
        size=max(11, int(round(font_size * 0.58))),
        role="mono",
        weight=600,
        cjk=False,
        family=font_family,
    )
    tc_str = format_timestamp(t, vtt=True)
    tag = f"REC {tc_str}"
    if cue.speaker:
        tag = f"{cue.speaker.upper()}  //  {tc_str}"
    draw.text(
        (layout.block_x, panel_y0 + pad_y * 0.55),
        tag,
        font=header_font,
        fill=_scale_alpha(accent, 0.95),
    )
    div_y = layout.block_y - pad_y * 0.42
    draw.line(
        [(layout.block_x, div_y), (panel_x1 - pad_x * 0.6, div_y)],
        fill=(255, 255, 255, 28),
        width=max(1, ss),
    )

    cursor_x: float | None = None
    cursor_y: float | None = None
    cursor_h: float = float(font_size)

    for ln in layout.lines:
        for pw in ln.words:
            prog = pw.word.progress_at(t)
            if prog <= 0.0:
                continue
            n_chars = len(pw.display_text)
            if prog >= 1.0:
                visible = pw.display_text
            else:
                k = max(1, int(math.ceil(prog * n_chars)))
                visible = pw.display_text[:k]

            draw.text(
                (pw.x, pw.y),
                visible,
                font=pw.font,
                fill=base_color,
            )
            vis_w = float(draw.textlength(visible, font=pw.font))
            cursor_x = pw.x + vis_w + font_size * 0.08
            cursor_y = pw.y + pw.height * 0.12
            cursor_h = pw.height * 0.76

    if cursor_x is not None and cursor_y is not None:
        blink_on = (int(t * 4.0) % 2) == 0 or (t < cue.end - 0.15)
        if blink_on:
            cw = max(3, int(round(font_size * 0.24)))
            draw.rectangle(
                [cursor_x, cursor_y, cursor_x + cw, cursor_y + cursor_h],
                fill=accent,
            )


def _render_speaker_badge(
    canvas: Image.Image,
    cue: CaptionCue,
    layout: CaptionLayout,
    spec: StyleSpec,
    t: float,
    ss: int,
    font_size: int,
    speaker_color: tuple[int, int, int, int],
    base_color: tuple[int, int, int, int],
    font_family: str | None,
) -> None:
    if not layout.lines:
        return

    pad_x = font_size * 0.72
    pad_y = font_size * 0.38
    stripe_w = max(5, int(round(font_size * 0.16)))

    panel_x0 = layout.block_x - pad_x * 1.18
    panel_y0 = layout.block_y - pad_y
    panel_x1 = layout.block_x + layout.block_width + pad_x * 0.95
    panel_y1 = layout.block_y + layout.block_height + pad_y

    _draw_soft_shadow_box(
        canvas,
        (panel_x0, panel_y0, panel_x1, panel_y1),
        radius=font_size * 0.22,
        fill=spec.panel_color,
        shadow_alpha=145,
        blur=font_size * 0.28,
        offset_y=font_size * 0.12,
        border=(255, 255, 255, 36),
        border_width=max(1, ss),
    )

    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle(
        [
            panel_x0 + font_size * 0.14,
            panel_y0 + font_size * 0.18,
            panel_x0 + font_size * 0.14 + stripe_w,
            panel_y1 - font_size * 0.18,
        ],
        radius=stripe_w * 0.5,
        fill=speaker_color,
    )

    speaker_label = (cue.speaker or "SPEAKER").strip()
    badge_font = pick_font_for_text(
        speaker_label,
        max(13, int(round(font_size * 0.60))),
        role="sans",
        weight=700,
        family=font_family,
    )
    disp_label = speaker_label.upper() if speaker_label.isascii() else speaker_label
    label_w = float(draw.textlength(disp_label, font=badge_font))
    try:
        b_asc, b_desc = badge_font.getmetrics()
        label_h = float(b_asc + b_desc)
    except AttributeError:
        label_h = font_size * 0.60

    dot_r = font_size * 0.12
    b_pad_x = font_size * 0.36
    b_pad_y = font_size * 0.18
    badge_w = b_pad_x * 2 + dot_r * 2 + font_size * 0.22 + label_w
    badge_h = label_h + b_pad_y * 2
    bx0 = panel_x0
    by0 = panel_y0 - badge_h - font_size * 0.16

    _draw_soft_shadow_box(
        canvas,
        (bx0, by0, bx0 + badge_w, by0 + badge_h),
        radius=badge_h * 0.45,
        fill=(18, 24, 36, 242),
        shadow_alpha=120,
        blur=font_size * 0.18,
        offset_y=font_size * 0.06,
        border=_scale_alpha(speaker_color, 0.85),
        border_width=max(2, int(round(1.5 * ss))),
    )

    draw = ImageDraw.Draw(canvas)
    dot_cx = bx0 + b_pad_x + dot_r
    dot_cy = by0 + badge_h * 0.5
    draw.ellipse(
        [dot_cx - dot_r, dot_cy - dot_r, dot_cx + dot_r, dot_cy + dot_r],
        fill=speaker_color,
    )
    draw.text(
        (dot_cx + dot_r + font_size * 0.22, by0 + b_pad_y),
        disp_label,
        font=badge_font,
        fill=(255, 255, 255, 255),
    )

    active_idx = _active_word_index(cue, t)
    for ln in layout.lines:
        for pw in ln.words:
            is_active = pw.word_index == active_idx and pw.word.start <= t < pw.word.end
            if is_active:
                fill = _blend_color((255, 255, 255, 255), speaker_color, 0.35)
            elif t >= pw.word.end:
                fill = (255, 255, 255, 255)
            else:
                fill = _scale_alpha(base_color, 0.82)

            _draw_text_with_shadow(
                canvas,
                pw.x,
                pw.y,
                pw.display_text,
                pw.font,
                fill=fill,
                stroke_width=0,
                shadow_color=(0, 0, 0, 150),
                shadow_offset=(0.0, font_size * 0.05),
                shadow_blur=font_size * 0.06,
            )


def _render_shorts_bold(
    canvas: Image.Image,
    cue: CaptionCue,
    layout: CaptionLayout,
    spec: StyleSpec,
    t: float,
    ss: int,
    font_size: int,
    accent: tuple[int, int, int, int],
    base_color: tuple[int, int, int, int],
    font_family: str | None,
) -> None:
    if not layout.lines:
        return

    stroke_w = max(3, int(round(font_size * spec.stroke_ratio)))
    active_idx = _active_word_index(cue, t)

    for ln in layout.lines:
        for pw in ln.words:
            is_active = pw.word_index == active_idx and pw.word.start <= t < pw.word.end
            if is_active:
                prog = pw.word.progress_at(t)
                pop = _ease_out_back(min(1.0, prog * 4.0))
                scale = 1.0 + 0.11 * pop
                pop_size = int(round(font_size * scale))
                pop_font = pick_font_for_text(
                    pw.display_text,
                    pop_size,
                    role=spec.font_role,
                    weight=spec.font_weight,
                    family=font_family,
                )
                dummy = ImageDraw.Draw(canvas)
                new_w = float(dummy.textlength(pw.display_text, font=pop_font))
                try:
                    asc, desc = pop_font.getmetrics()
                    new_h = float(asc + desc)
                except AttributeError:
                    new_h = pw.height * scale
                nx = pw.x + (pw.width - new_w) * 0.5
                ny = pw.y + (pw.height - new_h) * 0.5
                _draw_text_with_shadow(
                    canvas,
                    nx,
                    ny,
                    pw.display_text,
                    pop_font,
                    fill=accent,
                    stroke_width=max(3, int(round(pop_size * spec.stroke_ratio))),
                    stroke_fill=spec.stroke_color,
                    shadow_color=spec.shadow_color,
                    shadow_offset=(0.0, font_size * 0.11),
                    shadow_blur=font_size * 0.14,
                )
            else:
                _draw_text_with_shadow(
                    canvas,
                    pw.x,
                    pw.y,
                    pw.display_text,
                    pw.font,
                    fill=base_color,
                    stroke_width=stroke_w,
                    stroke_fill=spec.stroke_color,
                    shadow_color=spec.shadow_color,
                    shadow_offset=(0.0, font_size * 0.10),
                    shadow_blur=font_size * 0.12,
                )


def _draw_safe_zone_guide(canvas: Image.Image, safe_rect: tuple[int, int, int, int], ss: int) -> None:
    """Draw subtle broadcast safe-zone overlay guides when debug mode is enabled."""
    draw = ImageDraw.Draw(canvas)
    x0, y0, x1, y1 = safe_rect
    draw.rectangle([x0, y0, x1, y1], outline=(56, 189, 248, 120), width=max(1, ss))


def render_frame(
    track: CaptionTrack,
    t: float,
    config: RenderConfig,
    background: Image.Image | None = None,
) -> Image.Image:
    """Render a single RGBA frame at timestamp t seconds."""
    spec = get_style(config.style)
    ss = max(1, min(3, int(config.supersample)))
    w = int(config.width)
    h = int(config.height)
    sw = w * ss
    sh = h * ss

    cue = track.cue_at(t)
    opacity = _cue_opacity(cue, t, config.fade_in, config.fade_out) if cue else 0.0

    if (cue is None or opacity <= 0.001) and not config.show_safe_zone:
        if background is not None:
            bg = background.convert("RGBA")
            if bg.size != (w, h):
                bg = bg.resize((w, h), Image.Resampling.LANCZOS)
            return bg
        return Image.new("RGBA", (w, h), config.background_color)

    canvas = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    safe_zone = config.safe_zone or spec.default_safe_zone
    safe_rect = safe_zone.content_rect(sw, sh)

    if config.show_safe_zone:
        _draw_safe_zone_guide(canvas, safe_rect, ss)

    if cue is not None and opacity > 0.001:
        ref_dim = min(sw, sh) if spec.name == "shorts-bold" else sh
        font_size = int(
            round((config.font_size * ss) if config.font_size else (ref_dim * spec.default_font_ratio))
        )
        max_lines = config.max_lines if config.max_lines else spec.default_max_lines
        max_words = (
            config.max_words_per_line
            if config.max_words_per_line is not None
            else spec.default_max_words_per_line
        )
        position = config.position or spec.default_position
        align = "left" if spec.name in {"typewriter-archival", "speaker-badge"} else "center"
        uppercase = spec.name == "shorts-bold"
        pad_x = font_size * (0.9 if spec.name in {"typewriter-archival", "speaker-badge"} else 0.6)
        pad_y = font_size * (0.55 if spec.name in {"typewriter-archival", "speaker-badge"} else 0.35)

        words_to_layout = cue.words
        if spec.name == "shorts-bold" and max_words is not None and len(cue.words) > max_words * max_lines:
            chunk_size = max_words * max_lines
            active_i = max(0, _active_word_index(cue, t))
            chunk_idx = active_i // chunk_size
            words_to_layout = cue.words[chunk_idx * chunk_size : (chunk_idx + 1) * chunk_size]

        layout = layout_caption(
            words=words_to_layout,
            frame_width=sw,
            frame_height=sh,
            safe_rect=safe_rect,
            font_size=font_size,
            role=spec.font_role,
            weight=spec.font_weight,
            family=config.font_family,
            max_lines=max_lines,
            max_words_per_line=max_words,
            line_spacing=1.28 if spec.name != "shorts-bold" else 1.18,
            align=align,
            position=position,
            vertical_offset=config.vertical_offset,
            uppercase=uppercase,
            padding_x=pad_x,
            padding_y=pad_y,
        )

        if words_to_layout is not cue.words:
            offset = cue.words.index(words_to_layout[0])
            for ln in layout.lines:
                for pw in ln.words:
                    pw.word_index += offset

        accent = parse_color(config.accent_color, spec.accent_color) if config.accent_color else spec.accent_color
        base_color = parse_color(config.text_color, spec.base_text_color) if config.text_color else spec.base_text_color

        if spec.name == "docu-clean":
            _render_docu_clean(canvas, cue, layout, spec, t, ss, font_size, accent, base_color)
        elif spec.name == "word-pop":
            _render_word_pop(
                canvas, cue, layout, spec, t, ss, font_size, accent, base_color, config.font_family
            )
        elif spec.name == "karaoke-sweep":
            _render_karaoke_sweep(canvas, cue, layout, spec, t, ss, font_size, accent, base_color)
        elif spec.name == "typewriter-archival":
            _render_typewriter_archival(
                canvas, cue, layout, spec, t, ss, font_size, accent, base_color, config.font_family
            )
        elif spec.name == "speaker-badge":
            sp_color = resolve_speaker_color(cue.speaker, config.speaker_colors, accent)
            _render_speaker_badge(
                canvas, cue, layout, spec, t, ss, font_size, sp_color, base_color, config.font_family
            )
        elif spec.name == "shorts-bold":
            _render_shorts_bold(
                canvas, cue, layout, spec, t, ss, font_size, accent, base_color, config.font_family
            )

        if opacity < 0.999:
            arr = np.asarray(canvas, dtype=np.float32).copy()
            arr[:, :, 3] *= opacity
            canvas = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGBA")

    if ss > 1:
        canvas = canvas.resize((w, h), Image.Resampling.LANCZOS)

    if background is not None:
        bg = background.convert("RGBA")
        if bg.size != (w, h):
            bg = bg.resize((w, h), Image.Resampling.LANCZOS)
        bg.alpha_composite(canvas)
        return bg

    if config.background_color[3] > 0:
        bg = Image.new("RGBA", (w, h), config.background_color)
        bg.alpha_composite(canvas)
        return bg

    return canvas
