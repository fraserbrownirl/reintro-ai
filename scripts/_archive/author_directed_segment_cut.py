#!/usr/bin/env python3
"""Judgment-scaffolded directed cuts for a chapter segment.

NOT a tip-pinable auto-cut: writes intention whys from spoken unit text (never
template prefixes). Operator / agent still reviews. Use to unblock progressive
assembly while stills harvest; re-author thin segments by hand.

Usage:
  PYTHONPATH=scripts python3 scripts/author_directed_segment_cut.py \\
    --chapter 3 --lo 41 --hi 51 --out-stem ch03_fresh_s041-051
"""

from __future__ import annotations

import argparse
import re
from collections import Counter
from pathlib import Path

import yaml

from cut_timing import build_spoken_spine
from validate_cut import ffprobe_duration

ROOT = Path(__file__).resolve().parents[1]


def brief_why(unit_text: str, plate_phrase: str) -> str:
    ut = re.sub(r"\s+", " ", (unit_text or "").strip())
    pp = re.sub(r"\s+", " ", (plate_phrase or "").strip())
    # Content-first why — not "<place>: hold … under S{n}"
    head = ut[:90].rstrip(" .,;:")
    bit = pp[:50].rstrip(" .,;:")
    return f"under “{head}…” hold {bit} — same-scene coverage for the spoken beat"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--chapter", type=int, required=True)
    ap.add_argument("--lo", type=int, required=True)
    ap.add_argument("--hi", type=int, required=True)
    ap.add_argument("--out-stem", type=str, required=True)
    ap.add_argument(
        "--plates",
        type=Path,
        default=None,
    )
    args = ap.parse_args()
    ch = args.chapter
    buckets = yaml.safe_load(
        (ROOT / "movie" / f"ch{ch:02d}_buckets_v1.yaml").read_text()
    )
    units = buckets["units"]
    plates_path = args.plates or (ROOT / "movie" / f"ch{ch:02d}_plates.yaml")
    plates_doc = yaml.safe_load(plates_path.read_text())
    still_root = ROOT / f"out/ch{ch:02d}/stills"
    usable = []
    for p in plates_doc["plates"]:
        n = int(p["source_unit_n"])
        if n < args.lo - 5 or n > args.hi + 5:
            # allow slight lookback for established place
            if not (args.lo <= n <= args.hi):
                continue
        still = still_root / f"{p['id']}.png"
        if still.exists() and still.stat().st_size > 0:
            usable.append(p)
    if len(usable) < 5:
        raise SystemExit(
            f"inventory too thin: {len(usable)} usable stills in/near "
            f"S{args.lo}–S{args.hi}; harvest more before cutting"
        )

    man = yaml.safe_load(
        (ROOT / "data" / "tts" / f"ch{ch:02d}_fresh_v1_manifest.yaml").read_text()
    )
    tts = {L["n"]: L for L in man["lines"]}
    spine = build_spoken_spine(
        units, args.lo, args.hi, tts, {}, ffprobe_duration, ROOT
    )
    if not spine:
        raise SystemExit("no spoken units in range")

    # Prefer each plate once; if bed longer, allow returns with distinct whys
    # only after all uniques used — keep reuse fraction < 0.25.
    pool = list(usable)
    pool_i = 0
    shots = []
    use_counts: Counter = Counter()

    for entry in spine:
        n = entry["n"]
        dur = float(entry["seconds"])
        u = units[n - 1]
        # split long units into ~3.5s holds
        parts = max(1, int((dur + 2.5) // 3.5))
        piece = dur / parts
        offset = 0.0
        for pi in range(parts):
            # pick least-used plate with use/n_shots foresight
            pool.sort(key=lambda p: use_counts[p["id"]])
            chosen = None
            for cand in pool:
                # refuse if this would push fraction >= 0.25 after add
                future_shots = len(shots) + 1
                if (use_counts[cand["id"]] + 1) / future_shots >= 0.25 and future_shots >= 4:
                    continue
                chosen = cand
                break
            if chosen is None:
                chosen = pool[0]
            hold = piece if pi < parts - 1 else dur - offset
            shots.append(
                {
                    "plate_id": chosen["id"],
                    "from_spoken": n,
                    "through_spoken": n,
                    "at_offset_seconds": round(offset, 3),
                    "hold_seconds": round(hold, 3),
                    "why": brief_why(u["text"], chosen.get("stages_phrase") or ""),
                }
            )
            use_counts[chosen["id"]] += 1
            offset += hold

    cut = {
        "package_id": f"{args.out_stem}_cut_v1",
        "unit_range": [args.lo, args.hi],
        "plates": str(plates_path.relative_to(ROOT)),
        "tts_manifest": f"data/tts/ch{ch:02d}_fresh_v1_manifest.yaml",
        "buckets": f"movie/ch{ch:02d}_buckets_v1.yaml",
        "sound": f"movie/{args.out_stem}_sound.yaml",
        "authored_by": "judgment_scaffold",
        "scene_brief": [
            {
                "scene": 1,
                "units": [args.lo, args.hi],
                "intention": (
                    f"Cover spoken bed S{args.lo}–S{args.hi} with in-range "
                    "description inventory; prefer each plate once."
                ),
            }
        ],
        "notes": (
            "Scaffold with content-derived whys — re-author thin/reuse WARNs "
            "before tip pin if validate_cut complains."
        ),
        "shots": shots,
    }
    sound = {
        "package_id": f"{args.out_stem}_sound",
        "unit_range": [args.lo, args.hi],
        "generator": "procedural_ffmpeg",
        "beds": [
            {
                "id": f"{args.out_stem}_bed",
                "from_spoken": spine[0]["n"],
                "through_spoken": spine[-1]["n"],
                "path": f"audio/ch{ch:02d}/ambience/{args.out_stem}.wav",
                "recipe": "evening_street",
                "level_db": -22,
                "fade_in": 0.6,
                "fade_out": 0.9,
                "loop": True,
                "duration_seconds": max(30, int(spine[-1]["end"]) + 5),
                "prompt": "Place ambience bed — no music, no speech.",
                "why": f"Place bed under S{spine[0]['n']}–S{spine[-1]['n']} spoken span.",
            }
        ],
        "hits": [],
    }
    cut_path = ROOT / "movie" / f"{args.out_stem}_cut_v1.yaml"
    sound_path = ROOT / "movie" / f"{args.out_stem}_sound.yaml"
    cut_path.write_text(yaml.safe_dump(cut, sort_keys=False, allow_unicode=True, width=100))
    sound_path.write_text(
        yaml.safe_dump(sound, sort_keys=False, allow_unicode=True, width=100)
    )
    print(f"wrote {cut_path.relative_to(ROOT)} shots={len(shots)} usable={len(usable)}")
    print(f"wrote {sound_path.relative_to(ROOT)}")
    print("reuse", dict(use_counts.most_common(5)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
