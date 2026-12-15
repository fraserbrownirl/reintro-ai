#!/usr/bin/env python3
"""Shared pacing helpers for the illustrated-audiobook bed.

One home for the two things that made the VO feel sluggish:
  1. lead-silence trim  — Kokoro bakes ~0.3s of dead air onto every clip head
  2. context breath pad — a flat 0.35s after every line stalls quick dialog

Both the TTS renderer and the assembler import from here so the numbers can
never drift apart. Delivery *speed* lives per-speaker in data/voice_cast.yaml.
"""

from __future__ import annotations

import re
from thresholds import threshold

# Trim baked-in silence to these small margins (seconds).
LEAD_KEEP = threshold("pacing.lead_keep")
TAIL_KEEP = threshold("pacing.tail_keep")
SILENCE_DB = threshold("pacing.silence_db")


def word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9']+", text or ""))


def ends_sentence(text: str) -> bool:
    return (text or "").strip().rstrip("\"'”’)").endswith((".", "!", "?", "…", ":"))


def breath_pad(unit: dict) -> float:
    """Silence appended after a spoken line, sized to its rhythm.

    - snappy dialog (<=4 words): almost no gap, so back-and-forth stays taut
    - mid-thought (no terminal punctuation): short, it continues
    - narration that ends a sentence: a beat the next sentence does not attack through
    - long non-narration sentence end: a real beat
    - default sentence end: modest
    """
    text = (unit.get("text") or "").strip()
    bucket = unit.get("bucket")
    words = word_count(text)
    if bucket == "dialog" and words <= 4:
        return threshold("pacing.dialog_snap_pad")
    if not ends_sentence(text):
        return threshold("pacing.continuation_pad")
    if bucket == "narration":
        return threshold("pacing.narration_sentence_pad")
    if words >= 18:
        return threshold("pacing.long_sentence_pad")
    return threshold("pacing.sentence_pad")


def trim_filter() -> str:
    """ffmpeg -af value that strips lead+tail silence, leaving small margins."""
    return (
        f"silenceremove=start_periods=1:start_threshold={SILENCE_DB}dB:"
        f"start_silence={LEAD_KEEP},"
        f"areverse,"
        f"silenceremove=start_periods=1:start_threshold={SILENCE_DB}dB:"
        f"start_silence={TAIL_KEEP},"
        f"areverse"
    )
