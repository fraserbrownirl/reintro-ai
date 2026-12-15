#!/usr/bin/env python3
"""Merge chapter segments + agent batch outs → movie/ch0N_buckets_v1.yaml.

Prose verdicts come only from data/classify_batches_ch0N/batch_*_out.json
(agent-judged R1–R5). Code owns dialog_quote / scene_break / orphan close-quote
continuation (R1 structural), never keyword prose scoring.

Usage:
  python3 scripts/build_buckets.py --chapter 3
  python3 scripts/build_buckets.py --chapter 2
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]

from workroot import ACCELERANDO, add_work_argument, resolve_work  # noqa: E402


def batch_dir_for(chapter: int, root: Path | None = None, work_id: str = ACCELERANDO) -> Path:
    # ch01's batches were written before the _chNN name existed. That alias
    # is an Accelerando accident — another work's chapter 1 is not that directory.
    if work_id == ACCELERANDO:
        name = BATCH_DIR_ALIASES.get(chapter, f"classify_batches_ch{chapter:02d}")
    else:
        name = f"classify_batches_ch{chapter:02d}"
    return (root or ROOT) / "data" / name

ATTRIBUTION = re.compile(
    r"^(?:"
    r"(?:the\s+[\w\-]+(?:\s+[\w\-]+){0,6}\s+)?"
    r"(?:he|she|it|they|Manfred|Annette|Pam|Pamela|Gianni|Aineko|"
    r"Amber|Bob|Ivan|Jack|Spring-Heeled|Monica|Pierre|Alan|"
    r"suitcase|bellwether|cash register|monster|cat)"
    r")\s+(?:says?|asks?|replies?|mumbles?|sighs?|whispers?|snaps?|glyphs?|"
    r"adds?|mutters?|observes?|notes?|continues?|demands?|answers?)"
    r"(?:\s+\w+){0,6}\.?$",
    re.I,
)

BATCH_DIR_ALIASES = {
    1: "classify_batches",
}


def load_batch_outs(batch_dir: Path) -> dict[int, dict]:
    by_span: dict[int, dict] = {}
    paths = sorted(batch_dir.glob("batch_*_out.json"))
    if not paths:
        raise SystemExit(f"no batch outs in {batch_dir}")
    for path in paths:
        for row in json.loads(path.read_text()):
            idx = int(row["span_index"])
            bucket = row["bucket"]
            if bucket not in {"dialog", "narration", "description"}:
                raise SystemExit(f"{path.name} span {idx}: bad bucket {bucket!r}")
            if not (row.get("reason") or "").strip():
                raise SystemExit(f"{path.name} span {idx}: empty reason")
            by_span[idx] = row
    return by_span


# The next unit says these words were not uttered. Quotation marks are not
# speech when the prose immediately takes them back (he wanted to shout, he
# kept quiet). The agent's judgment stands; forcing dialog would perform a
# line the chapter says was swallowed.
UNSPOKEN = re.compile(
    r"\b(?:wanted to (?:shout|say|yell|scream|whisper|call)|"
    r"almost (?:said|shouted|yelled)|"
    r"(?:didn't|did not) (?:say|speak|shout)|"
    r"kept (?:quiet|silent)|"
    r"swallowed (?:the|his|her|their)|"
    r"bit (?:his|her|their) (?:tongue|lip)|"
    r"thought better of)\b",
    re.I,
)


def next_says_unspoken(text: str) -> bool:
    return bool(UNSPOKEN.search(text or ""))


def structural_override(
    sp: dict, prev_kind: str | None, next_text: str = ""
) -> tuple[str, str, bool] | None:
    """R1 structural cases code may assert; never general prose."""
    if sp["kind"] == "dialog_quote":
        if next_says_unspoken(next_text):
            return None
        return "dialog", "R1 in-world quoted speech.", False
    if sp["kind"] == "scene_break":
        return (
            "description",
            "R2 typographic scene break; structural, never spoken.",
            False,
        )
    stripped = sp["text"].strip()
    if (
        prev_kind == "dialog_quote"
        and '"' in stripped
        and not stripped.startswith('"')
        and stripped.endswith('"')
    ):
        return (
            "dialog",
            "R1 quote continuation — closing half of split quotation (spoken).",
            False,
        )
    if ATTRIBUTION.match(stripped):
        return (
            "description",
            "R3 dialog_attribution_crumb — attach to adjacent dialog, not VO.",
            False,
        )
    return None


def build_chapter(chapter: int, work_id: str = ACCELERANDO) -> Path:
    work = resolve_work(work_id)
    seg_path = work.root / "data" / f"ch{chapter:02d}_segments.json"
    if not seg_path.exists():
        raise SystemExit(f"missing segments: {seg_path}")
    batch_dir = batch_dir_for(chapter, work.root, work.id)
    out = work.root / "movie" / f"ch{chapter:02d}_buckets_v1.yaml"

    seg = json.loads(seg_path.read_text())
    spans = seg["spans"]
    meta = seg["meta"]
    class_by_span = load_batch_outs(batch_dir)

    units = []
    missing = []
    for i, sp in enumerate(spans):
        prev_kind = spans[i - 1]["kind"] if i else None
        next_text = spans[i + 1]["text"] if i + 1 < len(spans) else ""
        override = structural_override(sp, prev_kind, next_text)
        if override:
            bucket, reason, needs_review = override
        else:
            row = class_by_span.get(i)
            if row is None:
                missing.append(i)
                continue
            bucket = row["bucket"]
            reason = row["reason"]
            needs_review = bool(row.get("needs_review", False))
            if "R5" in reason and not needs_review:
                needs_review = True
        units.append(
            {
                "id": f"ch{chapter:02d}_u{i + 1:04d}",
                "source_lines": [sp["source_line"], sp["source_line"]],
                "bucket": bucket,
                "text": sp["text"],
                "reason": reason,
                "needs_review": needs_review,
            }
        )

    if missing:
        raise SystemExit(
            f"missing prose judgments for {len(missing)} spans "
            f"(e.g. {missing[:8]}); fill {batch_dir.relative_to(ROOT)} outs"
        )

    words: Counter = Counter()
    for u in units:
        words[u["bucket"]] += len(u["text"].split())

    if work.id == ACCELERANDO:
        movie_id = f"accelerando5_ch{chapter:02d}_source_script"
        version = {
            1: "a5_ch01_v1_agent",
            2: "a5_ch02_v2_agent",
            3: "a5_ch03_v1_agent",
        }.get(chapter, f"a5_ch{chapter:02d}_v1_agent")
        source_path = "source/accelerando.txt"
    else:
        movie_id = f"{work.id}_ch{chapter:02d}_source_script"
        version = f"{work.id}_ch{chapter:02d}_v1_agent"
        source_path = meta.get("path") or str(seg_path)

    doc = {
        "movie_id": movie_id,
        "version": version,
        "extractor": "agent",
        "model": "cursor-agent-session",
        "source": {
            "path": source_path,
            "line_start": meta["line_start"],
            "line_end": meta["line_end"],
            "sha256": meta["sha256"],
        },
        "bucket_model": {
            "dialog": "In-world character speech. Audio.",
            "narration": "Narrator VO — primary carrier. Audio.",
            "description": "Visual-only / non-spoken texture. Never audio.",
        },
        "stats": {
            "units": dict(Counter(u["bucket"] for u in units)),
            "words": dict(words),
            "needs_review": sum(1 for u in units if u.get("needs_review")),
        },
        "units": units,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml.dump(doc, sort_keys=False, allow_unicode=True, width=120))
    print(f"wrote {out.relative_to(ROOT)} units={len(units)} stats={doc['stats']}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--chapter", type=int, required=True)
    add_work_argument(ap)
    args = ap.parse_args()
    build_chapter(args.chapter, args.work)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
