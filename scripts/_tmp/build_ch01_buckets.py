#!/usr/bin/env python3
"""Merge segmenter + batch classifications → movie/ch01_buckets_v1.yaml.

Operator corrections live in the chapter YAML + docs/classification-rules.md.
Re-running this rebuilds from batch outs (legacy labels remapped) and can
overwrite corrections — prefer editing movie/ch01_buckets_v1.yaml directly.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
LEGACY = {"narrator_needed": "narration", "scene": "description"}


def main() -> int:
    seg = json.loads((ROOT / "data" / "ch01_segments.json").read_text())
    spans = seg["spans"]
    meta = seg["meta"]
    class_by_span: dict[int, dict] = {}
    for b in range(6):
        path = ROOT / "data" / "classify_batches" / f"batch_{b}_out.json"
        for row in json.loads(path.read_text()):
            class_by_span[row["span_index"]] = row

    units = []
    for i, sp in enumerate(spans):
        if sp["kind"] == "dialog_quote":
            bucket, reason, needs_review = "dialog", "In-world quoted speech.", False
        elif sp["kind"] == "scene_break":
            bucket, reason, needs_review = (
                "description",
                "Typographic scene break; structural, never spoken.",
                False,
            )
        else:
            row = class_by_span[i]
            bucket = LEGACY.get(row["bucket"], row["bucket"])
            reason = row["reason"]
            needs_review = bool(row.get("needs_review", False))
            if bucket == "dialog":
                bucket, reason, needs_review = (
                    "narration",
                    "Corrected: prose cannot be dialog.",
                    True,
                )
        units.append(
            {
                "id": f"ch01_u{i+1:04d}",
                "source_lines": [sp["source_line"], sp["source_line"]],
                "bucket": bucket,
                "text": sp["text"],
                "reason": reason,
                "needs_review": needs_review,
            }
        )

    words: Counter = Counter()
    for u in units:
        words[u["bucket"]] += len(u["text"].split())
    doc = {
        "movie_id": "accelerando5_ch01_source_script",
        "version": "a5_ch01_v7_narration",
        "extractor": "agent",
        "model": "cursor-agent-session",
        "source": {
            "path": "source/accelerando.txt",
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
    out = ROOT / "movie" / "ch01_buckets_v1.yaml"
    out.write_text(yaml.dump(doc, sort_keys=False, allow_unicode=True, width=120))
    print(f"wrote {out} units={len(units)} stats={doc['stats']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
