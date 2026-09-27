#!/usr/bin/env python3
"""Split cut shots that exceed MAX_HOLD_SECONDS, alternating same-scene plates.

Usage:
  python3 scripts/enforce_hold_cap.py \
    --cut movie/ch01_units_38-117_cut_v2.yaml \
    --alt-map movie/ch01_hold_alt_map.yaml \
    --out movie/ch01_units_38-117_cut_v2.yaml
"""

from __future__ import annotations

import argparse
import math
import subprocess
from pathlib import Path

import yaml

from cut_timing import MAX_HOLD_SECONDS, build_spoken_spine, collect_pre_rolls
from validate_cut import resolve_shots

ROOT = Path(__file__).resolve().parents[1]


def ffprobe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    ).strip()
    return float(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cut", type=Path, required=True)
    ap.add_argument("--alt-map", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument(
        "--max-hold",
        type=float,
        default=MAX_HOLD_SECONDS,
        help=f"default {MAX_HOLD_SECONDS}",
    )
    args = ap.parse_args()
    cut_path = args.cut if args.cut.is_absolute() else ROOT / args.cut
    out_path = args.out if args.out.is_absolute() else ROOT / args.out
    alt_path = args.alt_map if args.alt_map.is_absolute() else ROOT / args.alt_map

    cut = yaml.safe_load(cut_path.read_text())
    alts: dict[str, str] = yaml.safe_load(alt_path.read_text())["alts"]
    lo, hi = cut["unit_range"]
    tts = yaml.safe_load((ROOT / cut["tts_manifest"]).read_text())
    tts_by_n = {ln["n"]: ln for ln in tts["lines"]}
    units = yaml.safe_load((ROOT / cut["buckets"]).read_text())["units"]
    spoken_ns = {
        n
        for n, u in enumerate(units, 1)
        if lo <= n <= hi and u["bucket"] in ("narration", "dialog")
    }
    tts_by_n = {n: ln for n, ln in tts_by_n.items() if n in spoken_ns}
    pre_rolls = collect_pre_rolls(cut["shots"])
    spine = build_spoken_spine(
        units, lo, hi, tts_by_n, pre_rolls, ffprobe_duration, ROOT
    )
    resolved = resolve_shots(cut, spine)
    by_n = {s["n"]: s for s in spine}

    new_shots: list[dict] = []
    for sh, res in zip(cut["shots"], resolved):
        dur = float(res["seconds"])
        if dur <= args.max_hold + 1e-6:
            new_shots.append(sh)
            continue
        primary = sh["plate_id"]
        alt = alts.get(primary)
        if not alt:
            raise SystemExit(
                f"need alt plate for {primary} (hold {dur:.2f}s > {args.max_hold:g}s)"
            )
        fn = int(sh["from_spoken"])
        base_off = float(sh.get("at_offset_seconds") or 0.0)
        # Unit-relative offsets; pre_roll is already inside spine unit start.
        n_pieces = int(math.ceil(dur / args.max_hold))
        for i in range(n_pieces):
            piece_off = base_off + i * args.max_hold
            piece_dur = min(args.max_hold, dur - i * args.max_hold)
            plate = primary if i % 2 == 0 else alt
            piece = {
                "plate_id": plate,
                "from_spoken": fn,
                "through_spoken": sh.get("through_spoken", fn),
                "at_offset_seconds": round(piece_off, 3),
                "hold_seconds": round(piece_dur, 3),
                "why": (
                    f"{sh.get('why', '').strip()} "
                    f"[D5 split {i + 1}/{n_pieces} of {dur:.1f}s hold]"
                ).strip(),
            }
            if i == 0 and sh.get("pre_roll_seconds"):
                piece["pre_roll_seconds"] = sh["pre_roll_seconds"]
                # hold_seconds for opening piece includes pre_roll already in dur
            if sh.get("motion_preset") and i == 0:
                piece["motion_preset"] = sh["motion_preset"]
            new_shots.append(piece)

    cut = {**cut, "shots": new_shots}
    out_path.write_text(
        yaml.dump(cut, sort_keys=False, allow_unicode=True, width=100)
    )
    print(
        f"wrote {out_path.relative_to(ROOT)}  "
        f"shots {len(resolved)} → {len(new_shots)}  "
        f"max_hold={args.max_hold:g}s"
    )


if __name__ == "__main__":
    main()
