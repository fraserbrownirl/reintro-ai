#!/usr/bin/env python3
"""Resolve a sentence cite (S11) against a bucket YAML."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from accelerando5.cite import assign_cites, resolve, source_line  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Resolve S{n} → unit")
    ap.add_argument("cite", help="S11 / 11 (sentence number in chapter order)")
    ap.add_argument(
        "yaml_path",
        type=Path,
        nargs="?",
        default=ROOT / "movie" / "ch01_buckets_v1.yaml",
    )
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    units = yaml.safe_load(args.yaml_path.read_text())["units"]
    cites = assign_cites(units)

    try:
        hits = resolve(units, args.cite)
    except (ValueError, KeyError, IndexError) as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1

    id_to_cite = {u["id"]: c for u, c in zip(units, cites)}
    rows = []
    for u in hits:
        rows.append(
            {
                "cite": id_to_cite[u["id"]],
                "sentence": int(id_to_cite[u["id"]][1:]),
                "id": u["id"],
                "bucket": u["bucket"],
                "source_lines": u["source_lines"],
                "source_line": source_line(u),
                "text": u["text"],
                "reason": u.get("reason"),
            }
        )

    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
    else:
        for r in rows:
            print(
                f"{r['cite']}  {r['id']}  {r['bucket']}  src:{r['source_line']}"
            )
            print(f"  text: {r['text'].strip()[:200]}")
            print(f"  why:  {r['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
