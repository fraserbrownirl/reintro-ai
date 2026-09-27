"""Quote + sentence segmentation for three-bucket scripting.

Segmentation only — no prose bucket verdicts.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Iterator

DIALOG_RE = re.compile(r'"[^"]*"')
# Sentence end: . ! ? followed by space/end, not decimal/abbrev-heavy.
# Keep simple; agent may re-split mixed claims later.
SENT_RE = re.compile(r'(?<=[.!?])\s+(?=[A-Z"“])|(?<=[.!?])$')

CHAPTER_BOUNDS = {
    1: (5, 270),  # inclusive 1-indexed source lines; Ch2 title at 271
    2: (272, 587),  # Ch2 body; Ch3 title at 588
    3: (589, 917),  # Ch3 Tourist body; PART 2 / Ch4 title at 918–921
    4: (922, 1207),  # Ch4 Halo; Ch5 title at 1208
    5: (1209, 1732),  # Ch5 Router; Ch6 title at 1733
    6: (1734, 2084),  # Ch6 Nightfall; PART 3 at 2085–2087
    7: (2089, 2618),  # Ch7 Curator; Ch8 title at 2619
    8: (2620, 3032),  # Ch8 Elector; Ch9 title at 3033
    9: (3034, 3339),  # Ch9 Survivor through THE END
}


@dataclass
class RawSpan:
    """Unmarked span from the source (pre-classification)."""

    source_line: int
    kind: str  # "dialog_quote" | "prose" | "scene_break"
    text: str
    char_start: int  # within the source line
    char_end: int


def source_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_chapter_lines(
    source_path: Path, chapter: int = 1
) -> tuple[list[tuple[int, str]], dict]:
    start, end = CHAPTER_BOUNDS[chapter]
    all_lines = source_path.read_text(encoding="utf-8").splitlines()
    # 1-indexed inclusive → slice
    pairs = [(i, all_lines[i - 1]) for i in range(start, end + 1)]
    meta = {
        "path": str(source_path),
        "line_start": start,
        "line_end": end,
        "sha256": source_sha256(source_path),
        "chapter": chapter,
    }
    return pairs, meta


# Title abbreviations: period is not a sentence boundary (S147 "Mr." / "Dreadlock").
_TITLE_ABBREVS = frozenset(
    {
        "mr",
        "mrs",
        "ms",
        "dr",
        "prof",
        "sr",
        "jr",
        "st",
        "mt",
        "ft",
        "gen",
        "col",
        "lt",
        "sgt",
        "rev",
        "hon",
    }
)


def _is_title_abbrev(prose: str, dot_index: int, sent_start: int) -> bool:
    """True when '.' at dot_index closes a title abbrev (Mr./Dr./…) not a sentence."""
    if prose[dot_index] != ".":
        return False
    i = dot_index - 1
    while i >= sent_start and prose[i].isalpha():
        i -= 1
    token = prose[i + 1 : dot_index]
    return bool(token) and token.lower() in _TITLE_ABBREVS


def split_sentences(prose: str) -> list[tuple[int, int, str]]:
    """Return list of (start, end, text) relative to prose string."""
    if not prose:
        return []
    # Manual scan: split on .!? + whitespace + capital/quote (abbrev-aware)
    spans: list[tuple[int, int, str]] = []
    start = 0
    i = 0
    n = len(prose)
    while i < n:
        ch = prose[i]
        if ch in ".!?":
            if _is_title_abbrev(prose, i, start):
                i += 1
                continue
            # look ahead for sentence boundary
            j = i + 1
            while j < n and prose[j] in "\"'”’":
                j += 1
            if j >= n:
                spans.append((start, n, prose[start:n]))
                return spans
            if prose[j].isspace():
                k = j
                while k < n and prose[k].isspace():
                    k += 1
                if k < n and (prose[k].isupper() or prose[k] in "\"“"):
                    # include trailing quotes after punct in sentence
                    end = j
                    spans.append((start, end, prose[start:end]))
                    start = j  # keep whitespace with next? fidelity needs all chars
                    # whitespace between sentences stays with following sentence
                    i = j
                    continue
        i += 1
    if start < n:
        spans.append((start, n, prose[start:n]))
    return spans


def segment_line(source_line: int, line: str) -> list[RawSpan]:
    if line.strip() == "* * *":
        return [
            RawSpan(
                source_line=source_line,
                kind="scene_break",
                text=line,
                char_start=0,
                char_end=len(line),
            )
        ]

    spans: list[RawSpan] = []
    pos = 0
    for m in DIALOG_RE.finditer(line):
        if m.start() > pos:
            prose = line[pos : m.start()]
            for s, e, t in split_sentences(prose):
                spans.append(
                    RawSpan(
                        source_line=source_line,
                        kind="prose",
                        text=t,
                        char_start=pos + s,
                        char_end=pos + e,
                    )
                )
        spans.append(
            RawSpan(
                source_line=source_line,
                kind="dialog_quote",
                text=m.group(0),
                char_start=m.start(),
                char_end=m.end(),
            )
        )
        pos = m.end()
    if pos < len(line):
        prose = line[pos:]
        for s, e, t in split_sentences(prose):
            spans.append(
                RawSpan(
                    source_line=source_line,
                    kind="prose",
                    text=t,
                    char_start=pos + s,
                    char_end=pos + e,
                )
            )
    if not spans:
        spans.append(
            RawSpan(
                source_line=source_line,
                kind="prose",
                text=line,
                char_start=0,
                char_end=len(line),
            )
        )
    return spans


def _segment_pairs(
    pairs: list[tuple[int, str]], meta: dict
) -> tuple[list[RawSpan], dict]:
    spans: list[RawSpan] = []
    for line_no, text in pairs:
        spans.extend(segment_line(line_no, text))
    # fidelity: reconstruct each line
    from collections import defaultdict

    by_line: dict[int, str] = defaultdict(str)
    for sp in spans:
        by_line[sp.source_line] += sp.text
    for line_no, text in pairs:
        got = by_line[line_no]
        if got != text:
            raise AssertionError(
                f"segment fidelity fail line {line_no}:\n"
                f"  got: {got!r}\n  exp: {text!r}"
            )
    meta["span_count"] = len(spans)
    return spans, meta


def segment_chapter(source_path: Path, chapter: int = 1) -> tuple[list[RawSpan], dict]:
    pairs, meta = load_chapter_lines(source_path, chapter)
    return _segment_pairs(pairs, meta)


def segment_document(source_path: Path, chapter: int) -> tuple[list[RawSpan], dict]:
    """Segment a file that is itself one chapter, not a slice of a bound book.

    Accelerando is sliced by CHAPTER_BOUNDS. A workbook chapter is the whole
    file: line 1 through the end, same span contract.
    """
    all_lines = source_path.read_text(encoding="utf-8").splitlines()
    pairs = [(i, all_lines[i - 1]) for i in range(1, len(all_lines) + 1)]
    meta = {
        "path": str(source_path),
        "line_start": 1 if pairs else 0,
        "line_end": len(all_lines),
        "sha256": source_sha256(source_path),
        "chapter": chapter,
    }
    return _segment_pairs(pairs, meta)


def spans_as_dicts(spans: list[RawSpan]) -> list[dict]:
    return [asdict(s) for s in spans]
