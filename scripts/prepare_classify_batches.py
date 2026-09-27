#!/usr/bin/env python3
"""Split chapter segments into classify batches + judge sheets.

Agent judges write batch_*_out.json; build_buckets.py merges them.

Usage:
  python3 scripts/prepare_classify_batches.py --chapter 4
  python3 scripts/prepare_classify_batches.py --chapter 4 --batch-size 80
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

from workroot import add_work_argument, resolve_work  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", type=int, required=True)
    add_work_argument(ap)
    ap.add_argument("--batch-size", type=int, default=80)
    args = ap.parse_args()
    work = resolve_work(args.work)

    seg_path = work.root / "data" / f"ch{args.chapter:02d}_segments.json"
    if not seg_path.is_file():
        raise SystemExit(f"missing {seg_path} — run segment_chapter.py first")
    seg = json.loads(seg_path.read_text())
    spans = seg["spans"]
    batch_dir = work.root / "data" / f"classify_batches_ch{args.chapter:02d}"
    sheets = batch_dir / "_judge_sheets"
    batch_dir.mkdir(parents=True, exist_ok=True)
    sheets.mkdir(parents=True, exist_ok=True)

    n_batches = (len(spans) + args.batch_size - 1) // args.batch_size
    for b in range(n_batches):
        lo = b * args.batch_size
        hi = min(len(spans), lo + args.batch_size)
        rows = []
        sheet_lines = [f"# batch_{b}.json — {hi - lo} spans", ""]
        for i in range(lo, hi):
            sp = spans[i]
            prev = spans[i - 1] if i else None
            nxt = spans[i + 1] if i + 1 < len(spans) else None
            row = {
                "span_index": i,
                "cite": f"S{i + 1}",
                "kind": sp["kind"],
                "text": sp["text"],
                "prev_kind": prev["kind"] if prev else None,
                "next_kind": nxt["kind"] if nxt else None,
                "prev_text": prev["text"] if prev else "",
                "next_text": nxt["text"] if nxt else "",
                "source_line": sp["source_line"],
            }
            rows.append(row)
            sheet_lines.append(
                f"--- {row['cite']} kind={row['kind']} src:{row['source_line']}"
            )
            sheet_lines.append(row["text"])
            sheet_lines.append("")
        (batch_dir / f"batch_{b}.json").write_text(
            json.dumps(rows, indent=2, ensure_ascii=False) + "\n"
        )
        (sheets / f"batch_{b}.txt").write_text("\n".join(sheet_lines) + "\n")
        print(f"batch_{b}: spans {lo}–{hi - 1} ({hi - lo})")

    print(f"wrote {n_batches} batches under {batch_dir.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
