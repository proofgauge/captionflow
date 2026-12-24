"""Smart line wrapping and word-level bounding-box layout engine."""

from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

from .fonts import pick_font_for_text
from .models import WordTiming

_NO_LINE_START = set("、。，．！？）】」』・：；.,!?;:)")


@dataclass
class PositionedWord:
    """A measured word positioned within a laid-out line."""

    word: WordTiming
    word_index: int
    x: float
    y: float
    width: float
    height: float
    ascent: float
    descent: float
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont
    display_text: str


@dataclass
class PositionedLine:
    """A single horizontal line of positioned words."""

    words: list[PositionedWord]
    x: float
    y: float
    width: float
    height: float


@dataclass
class CaptionLayout:
    """Complete laid-out multi-line caption block."""

    lines: list[PositionedLine]
    block_x: float
    block_y: float
    block_width: float
    block_height: float


def _measure_word(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
) -> tuple[float, float, float, float]:
    """Return (advance_width, line_height, ascent, descent) for a text run."""
    adv = float(draw.textlength(text, font=font))
    try:
        ascent, descent = font.getmetrics()
    except AttributeError:
        bbox = draw.textbbox((0, 0), text or "Ag", font=font)
        ascent = max(1, bbox[3] - bbox[1])
        descent = int(ascent * 0.2)
    return adv, float(ascent + descent), float(ascent), float(descent)


def wrap_words(
    words: list[WordTiming],
    max_width: float,
    font_size: int,
    role: str = "sans",
    weight: int = 600,
    family: str | None = None,
    max_lines: int = 2,
    max_words_per_line: int | None = None,
    balanced: bool = True,
    uppercase: bool = False,
) -> list[list[tuple[int, WordTiming, str, ImageFont.FreeTypeFont | ImageFont.ImageFont, float, float, float, float]]]:
    """Wrap words into optically balanced lines respecting width and line caps."""
    if not words:
        return []

    dummy = Image.new("RGBA", (8, 8))
    draw = ImageDraw.Draw(dummy)

    measured: list[
        tuple[int, WordTiming, str, ImageFont.FreeTypeFont | ImageFont.ImageFont, float, float, float, float, float]
    ] = []
    for idx, w in enumerate(words):
        disp = w.text.upper() if (uppercase and not w.is_cjk) else w.text
        font = pick_font_for_text(disp, font_size, role=role, weight=weight, family=family)
        adv, lh, asc, desc = _measure_word(draw, disp, font)
        space_w = float(draw.textlength(" ", font=font)) if w.trailing_space else 0.0
        measured.append((idx, w, disp, font, adv, lh, asc, desc, space_w))

    def _line_width(items: list[tuple]) -> float:
        if not items:
            return 0.0
        total = sum(it[4] + it[8] for it in items[:-1]) + items[-1][4]
        return total

    # Greedy wrap first
    raw_lines: list[list[tuple]] = []
    current: list[tuple] = []
    for item in measured:
        cand = [*current, item]
        exceeds_w = len(current) > 0 and _line_width(cand) > max_width
        exceeds_n = (
            max_words_per_line is not None
            and len(current) >= max_words_per_line
        )
        # Avoid starting a line with forbidden punctuation
        first_ch = item[2][0] if item[2] else ""
        if (exceeds_w or exceeds_n) and first_ch not in _NO_LINE_START:
            raw_lines.append(current)
            current = [item]
        else:
            current = cand
    if current:
        raw_lines.append(current)

    # Balanced 2-line split when total fits nicely into 2 lines
    if balanced and len(raw_lines) == 2 and max_lines >= 2 and len(measured) >= 3:
        best_split: int | None = None
        best_diff = float("inf")
        for split in range(1, len(measured)):
            left = measured[:split]
            right = measured[split:]
            if max_words_per_line is not None and (
                len(left) > max_words_per_line or len(right) > max_words_per_line
            ):
                continue
            r_first = right[0][2][0] if right[0][2] else ""
            if r_first in _NO_LINE_START:
                continue
            lw = _line_width(left)
            rw = _line_width(right)
            if lw <= max_width and rw <= max_width:
                # Slight preference for bottom-heavy pyramid (classic broadcast subtitle aesthetic)
                diff = abs(lw - rw) + (0.08 * max_width if lw > rw * 1.15 else 0.0)
                if diff < best_diff:
                    best_diff = diff
                    best_split = split
        if best_split is not None:
            raw_lines = [measured[:best_split], measured[best_split:]]

    # Respect max_lines by merging overflow onto last line if needed (or keeping active window)
    if max_lines > 0 and len(raw_lines) > max_lines:
        kept = raw_lines[: max_lines - 1]
        tail: list[tuple] = []
        for ln in raw_lines[max_lines - 1 :]:
            tail.extend(ln)
        kept.append(tail)
        raw_lines = kept

    return [
        [(it[0], it[1], it[2], it[3], it[4], it[5], it[6], it[7]) for it in ln]
        for ln in raw_lines
    ]


def layout_caption(
    words: list[WordTiming],
    frame_width: int,
    frame_height: int,
    safe_rect: tuple[int, int, int, int],
    font_size: int,
    role: str = "sans",
    weight: int = 600,
    family: str | None = None,
    max_lines: int = 2,
    max_words_per_line: int | None = None,
    line_spacing: float = 1.28,
    align: str = "center",
    position: str = "bottom",
    vertical_offset: float = 0.0,
    uppercase: bool = False,
    padding_x: float = 0.0,
    padding_y: float = 0.0,
) -> CaptionLayout:
    """Compute exact pixel coordinates for all lines and words inside safe_rect."""
    sx0, sy0, sx1, sy1 = safe_rect
    avail_w = max(64.0, (sx1 - sx0) - 2.0 * padding_x)

    wrapped = wrap_words(
        words=words,
        max_width=avail_w,
        font_size=font_size,
        role=role,
        weight=weight,
        family=family,
        max_lines=max_lines,
        max_words_per_line=max_words_per_line,
        balanced=True,
        uppercase=uppercase,
    )
    if not wrapped:
        return CaptionLayout(lines=[], block_x=sx0, block_y=sy0, block_width=0.0, block_height=0.0)

    dummy = Image.new("RGBA", (8, 8))
    draw = ImageDraw.Draw(dummy)

    line_metrics: list[tuple[list[tuple], float, float]] = []
    for ln in wrapped:
        total_w = 0.0
        max_h = 0.0
        for i, item in enumerate(ln):
            _, w, _, font, adv, lh, _, _ = item
            space_w = float(draw.textlength(" ", font=font)) if (w.trailing_space and i < len(ln) - 1) else 0.0
            total_w += adv + space_w
            max_h = max(max_h, lh)
        line_metrics.append((ln, total_w, max_h))

    block_w = max(m[1] for m in line_metrics)
    step_heights = [m[2] * line_spacing for m in line_metrics[:-1]] + [line_metrics[-1][2]]
    block_h = sum(step_heights)

    # Vertical placement inside safe zone
    if position == "top":
        block_y = sy0 + padding_y
    elif position == "center":
        block_y = sy0 + ((sy1 - sy0) - block_h) * 0.5
    else:  # "bottom"
        block_y = sy1 - block_h - padding_y

    block_y += vertical_offset * frame_height
    block_y = max(float(sy0), min(float(sy1 - block_h), block_y))

    if align == "left":
        block_x = sx0 + padding_x
    elif align == "right":
        block_x = sx1 - padding_x - block_w
    else:
        block_x = sx0 + ((sx1 - sx0) - block_w) * 0.5

    lines: list[PositionedLine] = []
    cur_y = block_y
    for idx_ln, (ln, lw, lh) in enumerate(line_metrics):
        if align == "left":
            lx = sx0 + padding_x
        elif align == "right":
            lx = sx1 - padding_x - lw
        else:
            lx = sx0 + ((sx1 - sx0) - lw) * 0.5

        cur_x = lx
        pos_words: list[PositionedWord] = []
        for i, item in enumerate(ln):
            w_idx, w, disp, font, adv, word_h, asc, desc = item
            pos_words.append(
                PositionedWord(
                    word=w,
                    word_index=w_idx,
                    x=cur_x,
                    y=cur_y + (lh - word_h) * 0.5,
                    width=adv,
                    height=word_h,
                    ascent=asc,
                    descent=desc,
                    font=font,
                    display_text=disp,
                )
            )
            space_w = float(draw.textlength(" ", font=font)) if (w.trailing_space and i < len(ln) - 1) else 0.0
            cur_x += adv + space_w

        lines.append(PositionedLine(words=pos_words, x=lx, y=cur_y, width=lw, height=lh))
        cur_y += step_heights[idx_ln]

    return CaptionLayout(
        lines=lines,
        block_x=block_x,
        block_y=block_y,
        block_width=block_w,
        block_height=block_h,
    )
