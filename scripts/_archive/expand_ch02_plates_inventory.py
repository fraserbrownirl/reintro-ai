#!/usr/bin/env python3
"""Expand ch02 plate inventory to every stageable description unit.

Preserves existing multi-angle plates (plate_S*_2+) and still paths already on disk.
Writes movie/ch02_plates_auto.yaml. Does not generate images.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_ch02_plates_auto import (  # noqa: E402
    is_excluded,
    make_prompt,
    pick_phrase,
    pick_refs,
    norm,
)


def dump(path: Path, data: dict) -> None:
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--plates",
        type=Path,
        default=ROOT / "movie/ch02_plates_auto.yaml",
    )
    ap.add_argument(
        "--buckets",
        type=Path,
        default=ROOT / "movie/ch02_buckets_v1.yaml",
    )
    args = ap.parse_args()

    units = yaml.safe_load((ROOT / args.buckets).read_text())["units"]
    pkg = yaml.safe_load((ROOT / args.plates).read_text())
    by_id = {p["id"]: p for p in pkg["plates"]}
    staged = set(pkg.get("stageable_units") or [])
    excluded = list(pkg.get("excluded_units") or [])
    excl_ns = {e["n"] for e in excluded}
    added = 0

    for n, u in enumerate(units, 1):
        if u["bucket"] != "description":
            continue
        reason = is_excluded(u)
        if reason:
            if n not in excl_ns:
                excluded.append({"n": n, "id": u["id"], "reason": reason})
                excl_ns.add(n)
            continue
        staged.add(n)
        pid = f"plate_S{n}_1"
        if pid in by_id:
            continue
        phrase = pick_phrase(u["text"])
        if phrase not in u["text"]:
            nt = norm(u["text"])
            w = nt.split()
            phrase = " ".join(w[: min(8, len(w))])
            if phrase not in u["text"] and phrase not in nt:
                phrase = nt[:40]
        framing = "Medium cinematic still, grounded location light"
        entry = {
            "id": pid,
            "source_unit_n": n,
            "source_unit_id": u["id"],
            "bucket": "description",
            "stages_phrase": phrase if phrase in u["text"] else norm(u["text"])[:40],
            "description_text": norm(u["text"]),
            "framing": framing,
            "prompt": make_prompt(phrase, framing, u["text"]),
            "reference_images": pick_refs(u["text"]),
            "still_path": f"out/ch02/stills/{pid}.png",
            "reuse_of": None,
            "generator": "cursor_generate_image",
            "aspect_ratio": "16:9",
        }
        if entry["stages_phrase"] not in u["text"]:
            nt = u["text"]
            for L in range(min(80, len(nt)), 8, -1):
                if nt[:L] in nt:
                    entry["stages_phrase"] = nt.strip()[:L]
                    break
            else:
                entry["stages_phrase"] = nt.strip()[:40]
        by_id[pid] = entry
        added += 1

    plates = sorted(by_id.values(), key=lambda p: (int(p["source_unit_n"]), p["id"]))
    # drop excluded from stageable
    staged -= excl_ns
    pkg["plates"] = plates
    pkg["stageable_units"] = sorted(staged)
    pkg["excluded_units"] = sorted(excluded, key=lambda e: e["n"])
    pkg["plate_count"] = len(plates)
    pkg["notes"] = (
        "Expanded inventory: every stageable description unit has ≥1 plate entry. "
        "Generate missing stills before tip cut; multi-angles preserved."
    )
    dump(ROOT / args.plates, pkg)

    missing_still = [
        p["id"]
        for p in plates
        if not (ROOT / p["still_path"]).is_file()
    ]
    print(
        f"wrote {args.plates} plates={len(plates)} added={added} "
        f"missing_stills={len(missing_still)}"
    )
    for pid in missing_still[:30]:
        print(f"  MISSING {pid}")
    if len(missing_still) > 30:
        print(f"  … +{len(missing_still) - 30} more")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
