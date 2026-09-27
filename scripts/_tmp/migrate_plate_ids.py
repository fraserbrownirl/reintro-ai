#!/usr/bin/env python3
"""One-shot migration: positional plate ids -> unit-stable plate ids.

`plate_23_S32` encoded the shot's position in the whole package, so inserting a
shot at S28 renumbered S32 and S37 and quietly orphaned their stills. The new
id, `plate_S32_1`, encodes the unit and the shot's rank within that unit, which
nothing upstream can shift.

Renames the stills and rewrites every reference (cuts, timelines, sound, docs).
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STILLS = ROOT / "out" / "ch01_units_1-37" / "stills"
OLD_ID = re.compile(r"plate_(\d{2})_S(\d+)")


def mapping() -> dict[str, str]:
    by_unit: dict[int, list[tuple[int, str]]] = defaultdict(list)
    for f in STILLS.glob("plate_*_S*.png"):
        m = OLD_ID.fullmatch(f.stem)
        if m:
            by_unit[int(m.group(2))].append((int(m.group(1)), f.stem))
    out: dict[str, str] = {}
    for unit, entries in by_unit.items():
        for k, (_, stem) in enumerate(sorted(entries), 1):
            out[stem] = f"plate_S{unit}_{k}"
    return out


def main() -> None:
    ren = mapping()
    if not ren:
        print("no positional plate ids found — already migrated")
        return

    for old, new in sorted(ren.items()):
        src, dst = STILLS / f"{old}.png", STILLS / f"{new}.png"
        if src.exists():
            src.rename(dst)
            print(f"  {old}.png -> {new}.png")

    targets = [
        p
        for pat in ("movie/*.yaml", "docs/*.html", "docs/*.json")
        for p in ROOT.glob(pat)
    ]
    for path in targets:
        text = path.read_text()
        new_text = OLD_ID.sub(
            lambda m: ren.get(m.group(0), m.group(0)), text
        )
        if new_text != text:
            path.write_text(new_text)
            print(f"  rewrote refs in {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
