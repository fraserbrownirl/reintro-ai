#!/usr/bin/env python3
"""Segment a source chapter into unmarked spans (quotes + sentences)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from accelerando5.segment import (  # noqa: E402
    segment_chapter,
    segment_document,
    spans_as_dicts,
)
from workroot import ACCELERANDO, add_work_argument, resolve_work  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", type=int, required=True)
    add_work_argument(ap)
    ap.add_argument(
        "--source",
        type=Path,
        default=None,
        help="default: the work's chapter source (accelerando: source/accelerando.txt)",
    )
    # Derived from --chapter, never defaulted to a chapter: this used to write
    # ch01's segments whatever chapter you asked for, so `--chapter 5` would
    # have overwritten chapter 1 with chapter 5's spans.
    ap.add_argument("--out", type=Path, help="default: <work>/data/ch{NN}_segments.json")
    args = ap.parse_args()
    work = resolve_work(args.work)
    if work.id == ACCELERANDO:
        source = (
            args.source
            if args.source is not None and args.source.is_absolute()
            else ROOT / (args.source or Path("source") / "accelerando.txt")
        )
        segment = segment_chapter
    elif args.source is not None:
        source = args.source if args.source.is_absolute() else ROOT / args.source
        segment = segment_document
    else:
        source = work.chapter_source(args.chapter)
        segment = segment_document
    out = args.out or work.root / "data" / f"ch{args.chapter:02d}_segments.json"
    args.out = out if out.is_absolute() else work.root / out
    spans, meta = segment(source, args.chapter)
    try:
        meta["path"] = str(Path(meta["path"]).resolve().relative_to(ROOT))
    except (ValueError, OSError):
        pass
    meta["work"] = work.id
    args.out.parent.mkdir(parents=True, exist_ok=True)
    payload = {"meta": meta, "spans": spans_as_dicts(spans)}
    args.out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {args.out} spans={len(spans)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
