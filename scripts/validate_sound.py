#!/usr/bin/env python3
"""Validate a directed sound YAML (beds + accent hits).

Usage:
  python3 scripts/validate_sound.py --cut movie/ch01_units_1-37_cut.yaml
  python3 scripts/validate_sound.py --sound movie/ch01_units_1-37_sound.yaml
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
# Placeholder beds from auto-cut authors — not directed sound (D7 / class 20).
STUB_BED = re.compile(r"neutral bed|under auto cut|auto-?cut|TODO bed|placeholder", re.I)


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


def spoken_ns(units: list[dict], lo: int, hi: int) -> set[int]:
    return {
        n
        for n, u in enumerate(units, 1)
        if lo <= n <= hi and u["bucket"] in ("narration", "dialog")
    }


def validate(sound_path: Path, cut_path: Path | None = None) -> list[str]:
    errors: list[str] = []
    doc = yaml.safe_load(sound_path.read_text())
    if not isinstance(doc, dict):
        return ["sound YAML root must be a mapping"]

    if not doc.get("unit_range") or len(doc["unit_range"]) != 2:
        return ["sound YAML missing unit_range [lo, hi] (no silent default)"]
    lo, hi = doc["unit_range"]
    beds = doc.get("beds") or []
    hits = doc.get("hits") or []
    if not beds and not hits:
        errors.append("no beds or hits authored")

    cut = None
    units = None
    spoken: set[int] = set()
    if cut_path and cut_path.is_file():
        cut = yaml.safe_load(cut_path.read_text())
        buckets_rel = cut.get("buckets")
        if buckets_rel:
            units = yaml.safe_load((ROOT / buckets_rel).read_text())["units"]
            spoken = spoken_ns(units, lo, hi)
        ptr = cut.get("sound")
        if ptr and (ROOT / ptr).resolve() != sound_path.resolve():
            errors.append(
                f"cut.sound={ptr!r} does not match validated file "
                f"{sound_path.relative_to(ROOT)}"
            )

    for i, bed in enumerate(beds):
        bid = bed.get("id") or f"bed[{i}]"
        why = (bed.get("why") or "").strip()
        if not why:
            errors.append(f"bed {bid}: empty why")
        elif STUB_BED.search(why):
            errors.append(
                f"bed {bid}: stub/auto-cut why banned (D7 / audit class 20) — "
                f"{why[:80]}"
            )
        fn, tn = bed.get("from_spoken"), bed.get("through_spoken")
        if fn is None or tn is None:
            errors.append(f"bed {bid}: need from_spoken / through_spoken")
        elif spoken and (fn not in spoken or tn not in spoken):
            errors.append(f"bed {bid}: S{fn}–S{tn} not both in spoken bed")
        level = bed.get("level_db")
        if level is not None and not (-30 <= float(level) <= -12):
            errors.append(f"bed {bid}: level_db={level} outside [-30, -12]")
        path = ROOT / bed["path"] if bed.get("path") else None
        if not path or not path.is_file():
            errors.append(f"bed {bid}: missing stem {bed.get('path')}")
        elif path.is_file() and ffprobe_duration(path) < 0.5:
            errors.append(f"bed {bid}: stem too short")
        if not bed.get("recipe") and not bed.get("prompt"):
            errors.append(f"bed {bid}: need recipe (or prompt for docs)")

    # Directed place beds without any accent hits are often under-authored when
    # the spoken span names sonic events — emit advisory for the audit skill.
    if beds and not hits and units is not None:
        blob = " ".join(
            (units[n - 1].get("text") or "")
            for n in sorted(spoken)
        )
        if re.search(
            r"\b(ring|rings|chirp|bell|bells|knock|phone|tram|suitcase\s+says)\b",
            blob,
            re.I,
        ):
            print(
                "WARN sound: beds present but hits=0 while spoken bed names "
                "sonic events (D8 / audit class 20) — author accent hits or "
                "defend silence"
            )

    for i, hit in enumerate(hits):
        hid = hit.get("id") or f"hit[{i}]"
        if not (hit.get("why") or "").strip():
            errors.append(f"hit {hid}: empty why")
        at = hit.get("at_spoken")
        if at is None:
            errors.append(f"hit {hid}: need at_spoken")
        elif spoken and at not in spoken:
            errors.append(f"hit {hid}: at_spoken S{at} not in spoken bed")
        level = hit.get("level_db")
        if level is not None and not (-24 <= float(level) <= -8):
            errors.append(f"hit {hid}: level_db={level} outside [-24, -8]")
        path = ROOT / hit["path"] if hit.get("path") else None
        if not path or not path.is_file():
            errors.append(f"hit {hid}: missing stem {hit.get('path')}")
        if not hit.get("recipe") and not hit.get("prompt"):
            errors.append(f"hit {hid}: need recipe (or prompt for docs)")

    return errors


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--cut",
        type=Path,
        required=True,
        help="Cut YAML (required; no silent ch01 fallback)",
    )
    ap.add_argument(
        "--sound",
        type=Path,
        default=None,
        help="Sound YAML (default: cut.sound; must exist)",
    )
    args = ap.parse_args()
    cut_path = args.cut if args.cut.is_absolute() else ROOT / args.cut
    if not cut_path.is_file():
        print(f"FAIL: cut not found: {cut_path}", file=sys.stderr)
        sys.exit(1)
    cut = yaml.safe_load(cut_path.read_text())
    if not isinstance(cut, dict):
        print(f"FAIL: cut is not a mapping: {cut_path}", file=sys.stderr)
        sys.exit(1)
    if args.sound:
        sound_path = args.sound if args.sound.is_absolute() else ROOT / args.sound
    else:
        rel = cut.get("sound")
        if not rel:
            print(
                f"FAIL: {cut_path.relative_to(ROOT)} has no sound: pointer "
                f"and --sound not given",
                file=sys.stderr,
            )
            sys.exit(1)
        sound_path = ROOT / rel
    if not sound_path.is_file():
        print(f"FAIL: sound not found: {sound_path}", file=sys.stderr)
        sys.exit(1)

    # Refuse unit_range silent default inside validate when missing
    sound_doc = yaml.safe_load(sound_path.read_text())
    if not isinstance(sound_doc, dict) or not sound_doc.get("unit_range"):
        print(
            f"FAIL: {sound_path.relative_to(ROOT)} missing unit_range "
            f"(no [1,37] fallback)",
            file=sys.stderr,
        )
        sys.exit(1)

    errs = validate(sound_path, cut_path)
    if errs:
        for e in errs:
            print(f"  - {e}")
        print("sound validation FAILED")
        sys.exit(1)
    print(f"sound validation PASS ({sound_path.relative_to(ROOT)})")


if __name__ == "__main__":
    main()
