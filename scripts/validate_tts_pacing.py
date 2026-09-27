#!/usr/bin/env python3
"""Audit gate for TTS pacing (audit class 22).

Measures the delivered TTS manifest — not the cast request. For every rendered
line: compound = speed x atempo (missing fields default 1.0). FAIL when
compound > MAX_COMPOUND (1.25, matching render_venice_tts.MAX_COMPOUND_STRETCH)
or atempo >= MAX_ATEMPO (1.2).

Usage:
  python3 scripts/validate_tts_pacing.py --cut movie/ch01_fresh_s001-084_cut.yaml
  python3 scripts/validate_tts_pacing.py --master movie/ch01_master.yaml
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml
from thresholds import threshold

ROOT = Path(__file__).resolve().parents[1]

MAX_COMPOUND = threshold("tts.max_compound_stretch")
MAX_ATEMPO = threshold("tts.max_atempo")
# Manifests store atempo rounded to 3dp; a renderer that capped at exactly
# MAX_COMPOUND can re-multiply to ~1.2505. Tolerate write-rounding only.
EPS = 0.005


def manifest_for_cut(cut_path: Path) -> Path:
    cut = yaml.safe_load(cut_path.read_text())
    rel = cut.get("tts_manifest")
    if not rel:
        raise SystemExit(f"{cut_path}: no tts_manifest key")
    return ROOT / rel


def cuts_from_master(master_path: Path) -> list[Path]:
    doc = yaml.safe_load(master_path.read_text())
    segs = doc.get("segments")
    if not segs:
        raise SystemExit(f"{master_path}: no segments — not a master YAML?")
    return [ROOT / s["cut"] for s in segs]


def check_manifest(manifest_path: Path) -> tuple[list[str], int, float]:
    if not manifest_path.is_file():
        raise SystemExit(f"missing TTS manifest {manifest_path}")
    doc = yaml.safe_load(manifest_path.read_text())
    lines = doc.get("lines") or []
    errors: list[str] = []
    max_compound = 0.0
    for ln in lines:
        speed = float(ln.get("speed") or 1.0)
        atempo = float(ln.get("atempo") or 1.0)
        compound = speed * atempo
        max_compound = max(max_compound, compound)
        n = ln.get("n", "?")
        speaker = ln.get("speaker", "?")
        if atempo >= MAX_ATEMPO - EPS:
            errors.append(
                f"S{n} ({speaker}): atempo={atempo:g} >= {MAX_ATEMPO:g} — "
                f"raise the speaker's speed in data/voice_cast.yaml and re-render"
            )
        if compound > MAX_COMPOUND + EPS:
            errors.append(
                f"S{n} ({speaker}): speed={speed:g} x atempo={atempo:g} = "
                f"{compound:.3f} > {MAX_COMPOUND:g} compound cap"
            )
    return errors, len(lines), max_compound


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
        if not mp.is_file():
            raise SystemExit(f"missing master {mp}")
        cut_paths.extend(cuts_from_master(mp))
    for c in args.cut:
        cut_paths.append(c if c.is_absolute() else ROOT / c)

    failed = False
    for cp in cut_paths:
        if not cp.is_file():
            raise SystemExit(f"missing cut {cp}")
        manifest = manifest_for_cut(cp)
        errors, n_lines, max_compound = check_manifest(manifest)
        rel = manifest.relative_to(ROOT)
        if errors:
            failed = True
            for e in errors:
                print(f"  - {e}")
            print(f"FAIL tts pacing ({rel}) lines={n_lines}")
        else:
            print(
                f"PASS tts pacing ({rel}) lines={n_lines} "
                f"max_compound={max_compound:.3f}"
            )
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
