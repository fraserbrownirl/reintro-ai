#!/usr/bin/env python3
"""Gate: a directed cut must draw on a compositionally varied inventory.

Catches the 2/10 monoculture failure: one prompt template -> hundreds of
near-identical medium front-on shots of the protagonist, which cuts into a
slideshow no matter the timing (D16 / audit classes 1, 25).

Checks the plates actually USED by each segment cut:
  1. Prompt-template monoculture: if the most common normalized prompt prefix
     (first 8 words) covers > MAX_PREFIX_SHARE of used plates -> FAIL.
     A segment shorter than MIN_SHOTS_FOR_MIX is not a mix, so one plate
     being 100% of itself does not fail.
  2. Shot-size vocabulary: prompts are classified by composition keywords
     (wide/establishing, medium, close/insert, over-shoulder, environment).
     A segment using >= MIN_SHOTS_FOR_MIX shots with < MIN_DISTINCT_SIZES
     distinct sizes -> FAIL; no wide/establishing or environment plate in a
     segment -> WARN.

Usage:
  python3 scripts/validate_plate_variety.py --cut movie/ch02_fresh_s010-116_cut_v4.yaml
  python3 scripts/validate_plate_variety.py --master movie/ch02_master.yaml
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

import yaml

from derivation import OPERATORS
from thresholds import threshold

ROOT = Path(__file__).resolve().parents[1]

MAX_PREFIX_SHARE = threshold("variety.max_prefix_share")
PREFIX_WORDS = threshold("variety.prompt_prefix_words")
MIN_SHOTS_FOR_MIX = threshold("variety.min_shots_for_mix")
MIN_DISTINCT_SIZES = threshold("variety.min_distinct_sizes")

SIZE_CLASSES = [
    ("wide", re.compile(r"\b(wide|establishing|aerial|long shot|full[- ]length|vista)\b", re.I)),
    ("close", re.compile(r"\b(close[- ]?up|closeup|insert|detail|macro|tight on)\b", re.I)),
    ("ots", re.compile(r"\b(over[- ]the[- ]shoulder|OTS|from behind|back of)\b", re.I)),
    ("environment", re.compile(r"\b(empty|no people|environment only|unpeopled|room alone|corridor alone)\b", re.I)),
    ("medium", re.compile(r"\b(medium|mid[- ]shot|waist[- ]up|two[- ]shot)\b", re.I)),
]


def classify_size(prompt: str, plate: dict | None = None) -> str:
    """Composition class of a plate.

    A derived plate declares its operator, and the operator fixes the shot size,
    so there is nothing to guess. Only legacy text-rolled plates fall back to
    reading size words out of the prompt.
    """
    op = (plate or {}).get("derivation")
    if op in OPERATORS:
        return OPERATORS[op]["size"]
    for name, rx in SIZE_CLASSES:
        if rx.search(prompt):
            return name
    return "unclassified"


def prefix_monoculture_error(prompts: list[str]) -> str | None:
    """Share of one opening, only once a segment is long enough to be a mix.

    One plate is the whole of a one-shot scene. That share is 1.0 and it is
    not a template wearing many ids.
    """
    filled = [p for p in prompts if p.strip()]
    if len(filled) < MIN_SHOTS_FOR_MIX:
        return None
    prefixes = Counter(norm_prefix(p) for p in filled)
    if not prefixes:
        return None
    top_prefix, top_n = prefixes.most_common(1)[0]
    share = top_n / len(filled)
    if share <= MAX_PREFIX_SHARE:
        return None
    return (
        f"prompt monoculture: {top_n}/{len(filled)} used plates share the "
        f"same {PREFIX_WORDS}-word prompt prefix ({share:.0%} > "
        f"{MAX_PREFIX_SHARE:.0%}) — '{top_prefix[:70]}…' (D16 / class 25)"
    )


def norm_prefix(prompt: str) -> str:
    words = re.sub(r"\s+", " ", prompt.strip().lower()).split(" ")
    return " ".join(words[:PREFIX_WORDS])


def check_cut(cut_path: Path) -> list[str]:
    cut = yaml.safe_load(cut_path.read_text())
    if "unit_range" not in cut:
        raise SystemExit(f"{cut_path.name}: not a segment cut (no unit_range)")
    plates_path = ROOT / cut["plates"]
    plates_pkg = yaml.safe_load(plates_path.read_text())
    from source_figures import merged_plates

    plates = {
        p["id"]: p
        for p in merged_plates(plates_pkg.get("plates") or [], plates_path)
    }
    # A source screen is the page's own picture, not a composed shot size.
    shots = [
        sh
        for sh in (cut.get("shots") or [])
        if plates.get(sh.get("plate_id"), {}).get("inventory_kind") != "source_figure"
    ]
    used_ids = []
    for sh in shots:
        pid = sh.get("plate_id")
        if pid and pid in plates:
            used_ids.append(pid)
    uniq = list(dict.fromkeys(used_ids))
    errors: list[str] = []
    if not uniq:
        return [f"{cut_path.name}: no resolvable used plates"]

    prompts = {pid: (plates[pid].get("prompt") or "") for pid in uniq}

    # A one-shot scene is 100% of its own prefix. The size-mix floor already
    # refuses to demand a mix from a segment too short to carry one; the
    # prefix share uses that same floor so a gate or a single insert is not
    # a slideshow.
    mono = prefix_monoculture_error(list(prompts.values()))
    if mono:
        errors.append(mono)

    sizes = Counter(
        classify_size(prompts[pid], plates[pid]) for pid in uniq
    )
    n_shots = len(shots)
    distinct = [s for s in sizes if s != "unclassified"]
    if n_shots >= MIN_SHOTS_FOR_MIX and len(distinct) < MIN_DISTINCT_SIZES:
        errors.append(
            f"shot-size monoculture: {n_shots} shots draw on only "
            f"{len(distinct)} composition class(es) {dict(sizes)} — need >= "
            f"{MIN_DISTINCT_SIZES} of wide/medium/close/ots/environment (D16)"
        )
    if n_shots >= MIN_SHOTS_FOR_MIX and not (sizes.get("wide") or sizes.get("environment")):
        errors.append(
            f"no wide/establishing or environment-only plate among used "
            f"inventory — every shot is people-scale (D16 / class 25); harvest "
            f"or select at least one place-establishing angle"
        )
    if sizes.get("unclassified"):
        print(
            f"WARN {cut_path.name}: {sizes['unclassified']} used plate prompt(s) "
            f"name no composition class — prompts should state shot size"
        )
    return errors


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cut", type=Path, action="append", default=[])
    ap.add_argument("--master", type=Path, action="append", default=[])
    args = ap.parse_args()
    if not args.cut and not args.master:
        raise SystemExit("need --cut and/or --master (no silent defaults)")

    cut_paths: list[Path] = []
    for m in args.master:
        mp = m if m.is_absolute() else ROOT / m
        doc = yaml.safe_load(mp.read_text())
        segs = doc.get("segments")
        if not segs:
            raise SystemExit(f"{mp}: no segments — not a master YAML?")
        cut_paths.extend(ROOT / s["cut"] for s in segs)
    for c in args.cut:
        cut_paths.append(c if c.is_absolute() else ROOT / c)

    failed = False
    for cp in cut_paths:
        if not cp.is_file():
            raise SystemExit(f"missing cut {cp}")
        errs = check_cut(cp)
        rel = cp.relative_to(ROOT) if cp.is_relative_to(ROOT) else cp
        if errs:
            failed = True
            for e in errs:
                print(f"  - {e}")
            print(f"FAIL plate variety ({rel})")
        else:
            print(f"PASS plate variety ({rel})")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
