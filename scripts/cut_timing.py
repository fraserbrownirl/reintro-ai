#!/usr/bin/env python3
"""Shared spoken-spine timing for directed cuts (validate + assemble).

Includes D9 directed pickup: `pre_roll_seconds` on a shot inserts silence on
the VO spine *before* that spoken unit's audio, while picture/beds continue.
"""

from __future__ import annotations

import re
from pathlib import Path

from pacing import breath_pad
from thresholds import threshold

# Hard cap so directed pickup cannot become a slideshow hold (D2 / D9).
MAX_PRE_ROLL = threshold("pickup.max_pre_roll")

# How far a shot may sit from the moment its staged phrase is actually spoken.
# The phrase position is a proportional estimate inside a measured clip, so the
# tolerance absorbs reading rhythm; it is wide enough that a correctly placed
# shot never trips, and narrow enough that a picture two sentences early does.
PHRASE_WINDOW_TOLERANCE = threshold("phrase.window_tolerance")

# Hard cap on any single static plate on screen (D5). Operator 2026-08-02:
# marathon stills are a process failure, not taste. Split with a same-scene
# angle (D11) before this expires — do not raise the constant per cut.
MAX_HOLD_SECONDS = threshold("hold.max_seconds")


def plate_staging_unit(plate: dict) -> int:
    """Sentence the plate quotes on screen (R-P11), else its harvest unit.

    `serves_spoken` is that sentence. A bare integer is the sentence number.
    A note that starts with the cite (`S39 he checks the watch`) is the same
    number plus the reason it was chosen; the cite is what the cut seats on.
    """
    raw = plate.get("serves_spoken")
    if raw is None or raw == "":
        raw = plate.get("serves_beat")
    if raw is None or raw == "":
        src_n = plate.get("source_unit_n")
        return int(src_n) if src_n is not None else 0
    if isinstance(raw, int):
        return raw
    text = str(raw).strip()
    if text.isdigit():
        return int(text)
    cited = re.match(r"S(\d+)\b", text)
    if cited:
        return int(cited.group(1))
    src_n = plate.get("source_unit_n")
    return int(src_n) if src_n is not None else 0


def staging_source_distance(
    plate: dict, from_n: int, through_n: int, slack: int = 2
) -> int:
    """D12 nearness: staging unit inside the spoken span ± slack, else distance."""
    src = plate_staging_unit(plate)
    if from_n - slack <= src <= through_n + slack:
        return 0
    return min(abs(src - from_n), abs(src - through_n))


def phrase_window(spine_entry: dict, unit_text: str, phrase: str) -> dict | None:
    """When, inside a spoken unit, the staged phrase is being said.

    A plate harvested from narration stages particular words, and those words can
    arrive well into a long sentence — so "the picture is on the right unit" is
    not the same as "the picture is on the right words". There is no word-level
    alignment here: the phrase's character span is mapped proportionally onto the
    clip's MEASURED speech duration, which lands within a beat or so and needs no
    new dependency. Returns absolute seconds on the VO spine, or None when the
    phrase is not in the text (the literal-substring gate reports that).
    """
    text = re.sub(r"\s+", " ", (unit_text or "").strip())
    want = re.sub(r"\s+", " ", (phrase or "").strip())
    if not text or not want:
        return None
    idx = text.find(want)
    if idx < 0:
        return None
    # Speech only: strip the D9 pickup silence and the trailing breath pad, so a
    # long pre-roll cannot drag the estimate off the words.
    speech = max(
        float(spine_entry["seconds"])
        - float(spine_entry.get("pre_roll") or 0.0)
        - float(spine_entry.get("pad") or 0.0),
        0.0,
    )
    audio_start = float(spine_entry.get("audio_start", spine_entry["start"]))
    frac_start = idx / len(text)
    frac_end = min((idx + len(want)) / len(text), 1.0)
    return {
        "start": round(audio_start + frac_start * speech, 3),
        "end": round(audio_start + frac_end * speech, 3),
        "frac_start": round(frac_start, 4),
        "frac_end": round(frac_end, 4),
    }


def collect_pre_rolls(shots: list[dict]) -> dict[int, float]:
    """spoken unit n → pre_roll_seconds. Only shots that open a unit may declare it."""
    out: dict[int, float] = {}
    for sh in shots:
        pr = sh.get("pre_roll_seconds")
        if pr is None:
            continue
        fn = int(sh["from_spoken"])
        out[fn] = max(out.get(fn, 0.0), float(pr))
    return out


def build_spoken_spine(
    units: list[dict],
    lo: int,
    hi: int,
    tts_by_n: dict[int, dict],
    pre_rolls: dict[int, float],
    ffprobe_duration,
    root: Path,
) -> list[dict]:
    """Continuous VO bed. Each entry's `start` includes any D9 pre-roll silence."""
    spine: list[dict] = []
    t = 0.0
    for n, u in enumerate(units, 1):
        if n < lo or n > hi or u["bucket"] not in ("narration", "dialog"):
            continue
        if n not in tts_by_n:
            raise SystemExit(f"Missing TTS for spoken S{n}")
        audio = root / tts_by_n[n]["path"]
        if not audio.is_file():
            raise SystemExit(f"Missing audio file for S{n}: {audio}")
        pre = float(pre_rolls.get(n) or 0.0)
        pad = breath_pad(u)
        speech = ffprobe_duration(audio) + pad
        total = pre + speech
        spine.append(
            {
                "n": n,
                "id": u["id"],
                "bucket": u["bucket"],
                "speaker": tts_by_n[n]["speaker"],
                "audio": str(audio.relative_to(root)),
                "pre_roll": round(pre, 3),
                "pad": round(pad, 3),
                "start": round(t, 3),
                "audio_start": round(t + pre, 3),
                "seconds": round(total, 3),
                "end": round(t + total, 3),
            }
        )
        t += total
    return spine
