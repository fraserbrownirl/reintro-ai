#!/usr/bin/env python3
"""Every cut in the audit has been compared to the frame before it.

Place sheets ask whether a shot is still the scene's first room. Continuity
is the cut: the frame that just played, then the frame that replaces it.
The audit trace carries one written observation per cut, in play order.
A missing row is a cut nobody looked at. The same sentence on several cuts
is a stamp, which is the same failure.

  python3 scripts/validate_audit_continuity.py \
      --master movie/ch02_master.yaml \
      --audit docs/audits/ch02_2026-10-04.md
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import yaml

from thresholds import threshold
from watch_chapter import _load_shots, consecutive_pairs

SAW_MIN_WORDS = threshold("continuity.saw_min_words")
IDENTICAL_SAW = threshold("continuity.identical_saw_fail")
LAZY_SHARE = threshold("continuity.stamp_family_fail")

# Phrases that claim a look without recording one. Widen when a new family ships.
LAZY_SAW = re.compile(
    r"continuity holds|consistent with the previous|same scene continues|"
    r"matches the previous|no continuity break|gels with the previous|"
    r"sequential and consistent|looks continuous|holds continuity|"
    r"the frames gel|things gel",
    re.I,
)


def _section(text: str) -> str | None:
    match = re.search(r"^##\s+Continuity\s*$", text, re.M)
    if match is None:
        return None
    rest = text[match.end() :]
    nxt = re.search(r"^##\s+", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse_continuity(text: str) -> list[dict] | None:
    """Rows of the Continuity table, or None when the section is absent."""
    section = _section(text)
    if section is None:
        return None
    lines = [ln for ln in section.splitlines() if ln.strip().startswith("|")]
    if not lines:
        return []
    header = [c.lower() for c in _cells(lines[0])]
    index = {name: i for i, name in enumerate(header)}

    def col(cells: list[str], *names: str) -> str:
        for name in names:
            i = index.get(name)
            if i is not None and i < len(cells):
                return cells[i]
        return ""

    rows = []
    for line in lines[1:]:
        cells = _cells(line)
        if not cells or all(set(c) <= set("-: ") and c for c in cells):
            continue
        rows.append(
            {
                "prev": col(cells, "prev", "previous"),
                "curr": col(cells, "curr", "current"),
                "verdict": col(cells, "verdict").lower(),
                "saw": col(cells, "saw"),
            }
        )
    return rows


def _norm(saw: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", "", saw.lower())).strip()


def coverage_errors(master: Path, audit: Path, frames: Path | None = None) -> list[str]:
    shots, _plates = _load_shots(master)
    pairs = consecutive_pairs(shots)
    if not pairs:
        return []
    rows = parse_continuity(audit.read_text())
    if rows is None:
        return [
            f"no Continuity table for {len(pairs)} cuts — "
            "compare each frame to the one before it"
        ]
    errors: list[str] = []
    if len(rows) != len(pairs):
        errors.append(f"{len(rows)} observations for {len(pairs)} cuts")
    for n, (row, pair) in enumerate(zip(rows, pairs), start=1):
        if row["prev"] != pair["prev"] or row["curr"] != pair["curr"]:
            errors.append(
                f"cut {n} is {pair['prev']} → {pair['curr']}, "
                f"log has {row['prev'] or '—'} → {row['curr'] or '—'}"
            )
        if row["verdict"] not in ("hold", "break"):
            errors.append(f"cut {n} verdict is {row['verdict'] or 'blank'} — hold or break")
        words = row["saw"].split()
        if len(words) < SAW_MIN_WORDS:
            errors.append(
                f"cut {n} saw is {len(words)} words — name what the two frames show"
            )
    if len(rows) < len(pairs):
        missing = pairs[len(rows) : len(rows) + 3]
        errors.append(
            "missing " + ", ".join(f"{p['prev']} → {p['curr']}" for p in missing)
        )
    counts: dict[str, int] = {}
    lazy = 0
    for row in rows:
        key = _norm(row["saw"])
        if key:
            counts[key] = counts.get(key, 0) + 1
        if LAZY_SAW.search(row["saw"]):
            lazy += 1
    repeated = [text for text, n in counts.items() if n >= IDENTICAL_SAW]
    if repeated:
        errors.append(
            f"one observation repeated on {max(counts.values())} cuts — "
            "that is a stamp, not a look"
        )
    if rows and lazy / len(rows) >= LAZY_SHARE:
        errors.append(
            f"{lazy}/{len(rows)} observations use a lazy continuity phrase"
        )
    if frames is not None:
        errors.extend(_frame_errors(audit, frames))
    return errors


def _frame_errors(audit: Path, frames: Path) -> list[str]:
    """Every extracted movie frame is named in the trace."""
    if not frames.is_file():
        return [f"frames manifest missing: {frames}"]
    doc = yaml.safe_load(frames.read_text()) or {}
    ids = [str(fr.get("id") or "") for fr in (doc.get("frames") or []) if fr.get("id")]
    if not ids:
        return [f"frames manifest {frames.name} lists no frames"]
    text = audit.read_text()
    missing = [fid for fid in ids if not re.search(rf"\b{re.escape(fid)}\b", text)]
    if not missing:
        return []
    shown = ", ".join(missing[:5])
    return [
        f"{len(missing)} frame(s) not cited ({shown}) — "
        "open each extracted frame and name it in the Continuity table"
    ]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--master", type=Path, required=True)
    ap.add_argument("--audit", type=Path, required=True)
    ap.add_argument("--frames", type=Path, default=None)
    args = ap.parse_args()
    errors = coverage_errors(args.master, args.audit, args.frames)
    if errors:
        print(f"FAIL continuity ({len(errors)})")
        for line in errors[:12]:
            print(f"  {line}")
        return 1
    shots, _plates = _load_shots(args.master)
    print(f"PASS continuity ({len(consecutive_pairs(shots))} pairs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
