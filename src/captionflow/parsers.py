"""Parsers for SRT, WebVTT, and structured JSON caption files."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .models import CaptionCue, CaptionTrack, WordTiming

_SRT_TIME_RE = re.compile(
    r"(?:(?P<h>\d{1,2}):)?(?P<m>\d{2}):(?P<s>\d{2})[.,](?P<ms>\d{1,3})"
)
_VTT_VOICE_RE = re.compile(r"<v(?:\.[^\s>]+)?\s+([^>]+)>", re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"</?[^>]+>")
_ASS_TAG_RE = re.compile(r"\{[^}]+\}")
_BRACKET_SPEAKER_RE = re.compile(r"^\[([^\]]{1,40})\]\s*:?\s*(.+)$", re.DOTALL)
_COLON_SPEAKER_RE = re.compile(
    r"^([A-Z][A-Za-z0-9 .'-]{1,28}|[\u3040-\u30ff\u4e00-\u9fff]{1,12})\s*[:：]\s+(.+)$",
    re.DOTALL,
)
_VTT_INLINE_TS_RE = re.compile(r"<(\d{2}:\d{2}:\d{2}\.\d{3}|\d{2}:\d{2}\.\d{3})>")


def is_cjk_char(ch: str) -> bool:
    """Return True if character is in common CJK / Japanese / Korean ranges."""
    code = ord(ch)
    return (
        0x3040 <= code <= 0x30FF  # Hiragana & Katakana
        or 0x3400 <= code <= 0x4DBF  # CJK Ext A
        or 0x4E00 <= code <= 0x9FFF  # CJK Unified Ideographs
        or 0xAC00 <= code <= 0xD7AF  # Hangul
        or 0xFF00 <= code <= 0xFFEF  # Fullwidth forms
    )


def has_cjk(text: str) -> bool:
    return any(is_cjk_char(ch) for ch in text)


def parse_timestamp(raw: str) -> float:
    """Parse SRT/VTT timestamp like '00:01:23,450' or '01:23.450' into seconds."""
    m = _SRT_TIME_RE.search(raw.strip())
    if not m:
        raise ValueError(f"Invalid timestamp: {raw!r}")
    hours = int(m.group("h")) if m.group("h") is not None else 0
    minutes = int(m.group("m"))
    seconds = int(m.group("s"))
    ms_str = m.group("ms").ljust(3, "0")[:3]
    millis = int(ms_str)
    return hours * 3600.0 + minutes * 60.0 + seconds + millis / 1000.0


def format_timestamp(seconds: float, vtt: bool = False) -> str:
    """Format seconds as HH:MM:SS,mmm (SRT) or HH:MM:SS.mmm (VTT)."""
    s = max(0.0, seconds)
    total_ms = int(round(s * 1000))
    ms = total_ms % 1000
    total_s = total_ms // 1000
    sec = total_s % 60
    total_m = total_s // 60
    minutes = total_m % 60
    hours = total_m // 60
    sep = "." if vtt else ","
    return f"{hours:02d}:{minutes:02d}:{sec:02d}{sep}{ms:03d}"


def _extract_speaker_and_clean(raw_text: str) -> tuple[str | None, str]:
    """Extract optional speaker label and strip markup tags."""
    speaker: str | None = None
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n").strip()

    # WebVTT voice tag: <v Speaker Name>text</v>
    vm = _VTT_VOICE_RE.search(text)
    if vm:
        speaker = vm.group(1).strip()
        text = _VTT_VOICE_RE.sub("", text)

    text = _ASS_TAG_RE.sub("", text)
    text = _HTML_TAG_RE.sub("", text)
    text = re.sub(r"[ \t]+", " ", text)
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    joined = " ".join(lines).strip()

    if speaker is None:
        bm = _BRACKET_SPEAKER_RE.match(joined)
        if bm:
            speaker = bm.group(1).strip()
            joined = bm.group(2).strip()
        else:
            cm = _COLON_SPEAKER_RE.match(joined)
            if cm:
                cand = cm.group(1).strip()
                # Avoid mistaking time expressions or short URLs for speakers
                if not cand.isdigit() and cand.lower() not in {"http", "https"}:
                    speaker = cand
                    joined = cm.group(2).strip()

    return speaker, joined


def tokenize_for_timing(text: str) -> list[tuple[str, bool, bool]]:
    """Split text into (token, is_cjk, trailing_space) tuples.

    Latin words are kept intact; CJK runs are grouped into natural 1-3 char chunks
    (keeping trailing punctuation attached) so word-level highlights feel crisp.
    """
    tokens: list[tuple[str, bool, bool]] = []
    if not text.strip():
        return tokens

    # Split into alternating whitespace-separated Latin words and CJK spans
    pattern = re.compile(
        r"([\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uff00-\uffef"
        r"、。！？「」『』（）・ー]+)|([^\s\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff"
        r"\uac00-\ud7af\uff00-\uffef、。！？「」『』（）・ー]+)"
    )
    cjk_punct = set("、。！？，．・：；）」』】")
    parts = [m.group(0) for m in pattern.finditer(text)]

    for idx, part in enumerate(parts):
        next_part = parts[idx + 1] if idx + 1 < len(parts) else None
        if has_cjk(part):
            # Segment CJK span into compact 2-char display phrases (attaching punctuation)
            i = 0
            n = len(part)
            while i < n:
                chunk_end = min(n, i + 2)
                # Keep trailing punctuation attached to current chunk
                while chunk_end < n and part[chunk_end] in cjk_punct:
                    chunk_end += 1
                chunk = part[i:chunk_end]
                trailing = False
                if chunk_end == n and next_part is not None and not has_cjk(next_part):
                    trailing = True
                tokens.append((chunk, True, trailing))
                i = chunk_end
        else:
            trailing = next_part is not None
            tokens.append((part, False, trailing))

    return tokens


def estimate_word_timings(text: str, start: float, end: float) -> list[WordTiming]:
    """Estimate proportional word-level timestamps across [start, end].

    Weights each token by spoken length (character count, slightly higher per-char
    weight for CJK ideographs/kana, plus brief pause weight for sentence punctuation).
    """
    tokens = tokenize_for_timing(text)
    if not tokens:
        return []
    duration = max(0.05, end - start)

    weights: list[float] = []
    for tok, cjk, _ in tokens:
        clean = re.sub(r"[^\w\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]", "", tok)
        base = max(1.0, len(clean) * (2.2 if cjk else 1.0))
        if tok.endswith((".", "!", "?", "。", "！", "？")):
            base += 2.2
        elif tok.endswith((",", ";", ":", "、", "，")):
            base += 1.1
        weights.append(base)

    total_w = sum(weights) or 1.0
    cursor = start
    result: list[WordTiming] = []
    for i, ((tok, cjk, trailing), w) in enumerate(zip(tokens, weights, strict=True)):
        seg_dur = duration * (w / total_w)
        w_end = end if i == len(tokens) - 1 else cursor + seg_dur
        result.append(
            WordTiming(
                text=tok,
                start=cursor,
                end=max(cursor + 0.01, w_end),
                is_cjk=cjk,
                trailing_space=trailing,
            )
        )
        cursor = w_end
    return result


def parse_srt(content: str, title: str | None = None) -> CaptionTrack:
    """Parse SubRip (.srt) text into a CaptionTrack with word timings."""
    cleaned = content.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\s*\n+", cleaned.strip())
    cues: list[CaptionCue] = []

    for block in blocks:
        lines = [ln for ln in block.split("\n") if ln.strip() != ""]
        if not lines:
            continue
        ts_idx = 0
        if "-->" not in lines[0] and len(lines) > 1 and "-->" in lines[1]:
            ts_idx = 1
        if "-->" not in lines[ts_idx]:
            continue

        ts_line = lines[ts_idx]
        left, right = ts_line.split("-->", 1)
        start = parse_timestamp(left)
        end = parse_timestamp(right.split()[0])
        if end <= start:
            end = start + 0.5

        body = "\n".join(lines[ts_idx + 1 :])
        speaker, text = _extract_speaker_and_clean(body)
        if not text:
            continue
        words = estimate_word_timings(text, start, end)
        cues.append(
            CaptionCue(
                index=len(cues) + 1,
                start=start,
                end=end,
                text=text,
                speaker=speaker,
                words=words,
            )
        )

    return CaptionTrack(cues=cues, title=title)


def _parse_vtt_inline_words(raw_body: str, start: float, end: float) -> list[WordTiming] | None:
    """If a VTT cue uses inline <00:00:01.200> word timestamps, extract them."""
    if not _VTT_INLINE_TS_RE.search(raw_body):
        return None
    # Strip <c>, </c>, <v ...>, etc. except timestamp tags
    stripped = re.sub(r"<(?!\d{2}:\d{2})[^>]+>", "", raw_body)
    parts = _VTT_INLINE_TS_RE.split(stripped)
    # parts = [text_before_first_ts, ts1, text1, ts2, text2, ...]
    raw_items: list[tuple[str, float]] = []
    if parts[0].strip():
        raw_items.append((parts[0].strip(), start))
    for i in range(1, len(parts), 2):
        ts_val = parse_timestamp(parts[i])
        seg_text = parts[i + 1].strip() if i + 1 < len(parts) else ""
        if seg_text:
            raw_items.append((seg_text, ts_val))

    if not raw_items:
        return None

    words: list[WordTiming] = []
    for idx, (seg, t0) in enumerate(raw_items):
        t1 = raw_items[idx + 1][1] if idx + 1 < len(raw_items) else end
        t1 = max(t0 + 0.03, t1)
        sub_tokens = estimate_word_timings(seg, t0, t1)
        words.extend(sub_tokens)
    for i in range(len(words) - 1):
        if not words[i].is_cjk and not words[i + 1].is_cjk:
            words[i] = WordTiming(
                text=words[i].text,
                start=words[i].start,
                end=words[i].end,
                is_cjk=words[i].is_cjk,
                trailing_space=True,
            )
    return words


def parse_vtt(content: str, title: str | None = None) -> CaptionTrack:
    """Parse WebVTT (.vtt) text into a CaptionTrack with word timings."""
    cleaned = content.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\s*\n+", cleaned.strip())
    cues: list[CaptionCue] = []

    for block in blocks:
        lines = [ln for ln in block.split("\n") if ln.strip() != ""]
        if not lines:
            continue
        first = lines[0].strip()
        if first.upper().startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            continue

        ts_idx = 0
        if "-->" not in lines[0] and len(lines) > 1 and "-->" in lines[1]:
            ts_idx = 1
        if "-->" not in lines[ts_idx]:
            continue

        ts_line = lines[ts_idx]
        left, right = ts_line.split("-->", 1)
        start = parse_timestamp(left)
        end = parse_timestamp(right.split()[0])
        if end <= start:
            end = start + 0.5

        raw_body = "\n".join(lines[ts_idx + 1 :])
        speaker, text = _extract_speaker_and_clean(raw_body)
        if not text:
            continue

        inline_words = _parse_vtt_inline_words(raw_body, start, end)
        words = inline_words if inline_words else estimate_word_timings(text, start, end)
        cues.append(
            CaptionCue(
                index=len(cues) + 1,
                start=start,
                end=end,
                text=text,
                speaker=speaker,
                words=words,
            )
        )

    return CaptionTrack(cues=cues, title=title)


def parse_json(content: str | dict[str, Any] | list[Any], title: str | None = None) -> CaptionTrack:
    """Parse structured JSON caption data (with optional word-level timestamps).

    Accepts either:
      - {"title": ..., "cues": [{"start": 0.0, "end": 2.5, "text": "...", "speaker": "...", "words": [...]}]}
      - [{"start": 0.0, "end": 2.5, "text": "...", "words": [...]}]
    """
    data = json.loads(content) if isinstance(content, str) else content
    if isinstance(data, dict):
        track_title = title or data.get("title")
        raw_cues = data.get("cues") or data.get("segments") or []
    elif isinstance(data, list):
        track_title = title
        raw_cues = data
    else:
        raise ValueError("JSON captions must be an object with 'cues' or a list of cues.")

    cues: list[CaptionCue] = []
    for item in raw_cues:
        if not isinstance(item, dict):
            continue
        start = float(item["start"])
        end = float(item["end"])
        if end <= start:
            end = start + 0.5
        raw_text = str(item.get("text", "")).strip()
        speaker = item.get("speaker")
        if speaker is not None:
            speaker = str(speaker).strip() or None
        raw_words = item.get("words") or []

        words: list[WordTiming] = []
        if raw_words:
            for idx, w in enumerate(raw_words):
                w_text = str(w.get("text") or w.get("word") or "").strip()
                if not w_text:
                    continue
                w_start = float(w.get("start", start))
                w_end = float(w.get("end", max(w_start + 0.05, end)))
                cjk = has_cjk(w_text)
                next_w = raw_words[idx + 1] if idx + 1 < len(raw_words) else None
                next_text = (
                    str(next_w.get("text") or next_w.get("word") or "").strip()
                    if isinstance(next_w, dict)
                    else ""
                )
                trailing = bool(next_text) and not (cjk and has_cjk(next_text))
                words.append(
                    WordTiming(
                        text=w_text,
                        start=w_start,
                        end=max(w_start + 0.01, w_end),
                        is_cjk=cjk,
                        trailing_space=trailing,
                    )
                )
            if not raw_text:
                pieces = [w.text + (" " if w.trailing_space else "") for w in words]
                raw_text = "".join(pieces).strip()
        else:
            if not raw_text:
                continue
            words = estimate_word_timings(raw_text, start, end)

        cues.append(
            CaptionCue(
                index=len(cues) + 1,
                start=start,
                end=end,
                text=raw_text,
                speaker=speaker,
                words=words,
                meta=dict(item.get("meta") or {}),
            )
        )

    return CaptionTrack(cues=cues, title=track_title)


def parse_captions(content: str, fmt: str = "auto", title: str | None = None) -> CaptionTrack:
    """Auto-detect and parse SRT, WebVTT, or JSON caption text."""
    fmt_low = fmt.lower().strip().lstrip(".")
    stripped = content.lstrip("\ufeff").strip()
    if fmt_low == "auto":
        if stripped.startswith("{") or stripped.startswith("["):
            fmt_low = "json"
        elif stripped.upper().startswith("WEBVTT"):
            fmt_low = "vtt"
        else:
            fmt_low = "srt"

    if fmt_low == "json":
        return parse_json(stripped, title=title)
    if fmt_low == "vtt":
        return parse_vtt(stripped, title=title)
    if fmt_low == "srt":
        return parse_srt(stripped, title=title)
    raise ValueError(f"Unsupported caption format: {fmt!r}")


def load_captions(path: str | Path) -> CaptionTrack:
    """Load captions from a .srt, .vtt, or .json file on disk."""
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    ext = p.suffix.lower().lstrip(".")
    fmt = ext if ext in {"srt", "vtt", "json"} else "auto"
    return parse_captions(text, fmt=fmt, title=p.stem)
