"""Tests for SRT, WebVTT, JSON parsers and word-timing estimation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from captionflow.parsers import (
    estimate_word_timings,
    format_timestamp,
    load_captions,
    parse_captions,
    parse_json,
    parse_srt,
    parse_timestamp,
    parse_vtt,
)


def test_parse_and_format_timestamp_roundtrip() -> None:
    t = parse_timestamp("01:02:03,450")
    assert abs(t - 3723.45) < 1e-6
    assert format_timestamp(t, vtt=False) == "01:02:03,450"
    assert format_timestamp(t, vtt=True) == "01:02:03.450"


def test_parse_short_vtt_timestamp() -> None:
    assert abs(parse_timestamp("02:15.250") - 135.25) < 1e-6


def test_parse_invalid_timestamp_raises() -> None:
    with pytest.raises(ValueError):
        parse_timestamp("not-a-timestamp")


def test_parse_srt_with_speaker_brackets_and_proportional_timing() -> None:
    srt = """1
00:00:00,000 --> 00:00:03,000
[DR. VANCE] Beneath three meters of ash, the scroll survived.

2
00:00:03,200 --> 00:00:06,000
NARRATOR: Every word remained legible.
"""
    track = parse_srt(srt)
    assert len(track.cues) == 2
    assert track.cues[0].speaker == "DR. VANCE"
    assert track.cues[1].speaker == "NARRATOR"
    assert track.speakers == ["DR. VANCE", "NARRATOR"]
    assert track.duration == pytest.approx(6.0)
    words = track.cues[0].words
    assert len(words) == 8
    assert words[0].start == pytest.approx(0.0)
    assert words[-1].end == pytest.approx(3.0)
    # Monotonic non-overlapping word timings
    for a, b in zip(words, words[1:], strict=False):
        assert a.end <= b.start + 1e-6


def test_parse_vtt_voice_tag_and_inline_word_timestamps() -> None:
    vtt = """WEBVTT

NOTE Documentary sample

00:00:00.000 --> 00:00:02.400
<v Elena>Hello <00:00:00.800>world <00:00:01.600>today</v>
"""
    track = parse_vtt(vtt)
    assert len(track.cues) == 1
    cue = track.cues[0]
    assert cue.speaker == "Elena"
    assert len(cue.words) == 3
    assert cue.words[0].text == "Hello"
    assert cue.words[1].start == pytest.approx(0.8)
    assert cue.words[2].start == pytest.approx(1.6)


def test_parse_json_with_explicit_word_timings() -> None:
    payload = {
        "title": "Episode 1",
        "cues": [
            {
                "start": 1.0,
                "end": 2.5,
                "speaker": "Host",
                "text": "Watch closely",
                "words": [
                    {"text": "Watch", "start": 1.0, "end": 1.6},
                    {"text": "closely", "start": 1.6, "end": 2.5},
                ],
            }
        ],
    }
    track = parse_json(json.dumps(payload))
    assert track.title == "Episode 1"
    assert len(track.cues) == 1
    assert track.cues[0].words[0].end == pytest.approx(1.6)
    assert track.cues[0].words[1].end == pytest.approx(2.5)


def test_cjk_tokenization_and_timing() -> None:
    words = estimate_word_timings("古代の写本は千年を超えて語りかける。", 0.0, 3.0)
    assert len(words) >= 5
    assert all(w.is_cjk for w in words)
    assert words[0].start == pytest.approx(0.0)
    assert words[-1].end == pytest.approx(3.0)


def test_auto_detect_and_load_captions(tmp_path: Path) -> None:
    p = tmp_path / "sample.vtt"
    p.write_text("WEBVTT\n\n00:00:00.000 --> 00:00:01.500\nHello VTT\n", encoding="utf-8")
    track = load_captions(p)
    assert track.title == "sample"
    assert len(track.cues) == 1
    assert parse_captions('[{"start":0,"end":1,"text":"Hi"}]').cues[0].text == "Hi"
