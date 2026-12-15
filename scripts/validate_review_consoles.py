#!/usr/bin/env python3
"""Fail when review HTML lags tip YAML (director harvest / audit class 21).

Tip cut pins are derived from master YAML segments — not hardcoded _vN names.

Usage:
  python3 scripts/validate_review_consoles.py
  python3 scripts/validate_review_consoles.py --master movie/ch02_master.yaml
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def check_buckets(html_path: Path, yaml_path: Path) -> list[str]:
    errors: list[str] = []
    if not html_path.is_file():
        return [f"missing buckets HTML {html_path}"]
    if not yaml_path.is_file():
        return [f"missing buckets YAML {yaml_path}"]
    units = yaml.safe_load(yaml_path.read_text())["units"]
    html = html_path.read_text()
    for i, u in enumerate(units):
        n = i + 1
        m = re.search(rf'<tr[^>]*data-cite="S{n}"[^>]*>', html)
        if not m:
            errors.append(f"buckets HTML missing S{n}")
            continue
        tag = m.group(0)
        if 'class="break-row"' in tag:
            got = "description"
        else:
            cm = re.search(r'class="row\s+(\w+)"', tag)
            if not cm:
                errors.append(f"buckets HTML S{n}: no row class")
                continue
            got = cm.group(1)
        if got != u["bucket"]:
            errors.append(f"S{n}: HTML={got} YAML={u['bucket']}")
    return errors


def check_cut_html(html_path: Path, cut_path: Path) -> list[str]:
    errors: list[str] = []
    if not html_path.is_file():
        return [f"missing cut HTML {html_path} (re-render from {cut_path})"]
    cut = yaml.safe_load(cut_path.read_text())
    if not cut:
        return [f"cut YAML empty/unreadable: {cut_path}"]
    html = html_path.read_text()
    n_shots = len(cut.get("shots") or [])
    if "rule-D15" not in html and "D15" not in html:
        errors.append(f"{html_path.name}: sticky rules missing D15")
    shot_mentions = len(re.findall(r"plate_S\d+_\d+", html))
    if shot_mentions < n_shots:
        errors.append(
            f"{html_path.name}: plate mentions {shot_mentions} < cut shots {n_shots} "
            f"(re-render from {cut_path})"
        )
    if cut_path.name not in html and str(cut_path) not in html:
        if "Source" in html and cut_path.stem.split("_cut")[0] not in html:
            errors.append(f"{html_path.name}: does not reference tip cut {cut_path.name}")
    return errors


def check_artifact_labels() -> list[str]:
    """A derived artifact may not disagree with its own filename.

    `movie/ch01_units_1-37_timeline.yaml` held a ch02 timeline — a stale render
    of `ch02_fresh_s795-921_cut.yaml` squatting on a ch01 name — so the ch01 cut
    console showed ch02 stills to anyone reviewing ch01. Writers derive their
    output path from the cut now, but a wrong default only has to fire once and
    nothing afterwards notices: the file reads fine, it is just about a
    different movie. Cheap to check, invisible otherwise.
    """
    errors: list[str] = []
    for path in sorted((ROOT / "movie").glob("*_timeline*.yaml")):
        doc = yaml.safe_load(path.read_text()) or {}
        declared = doc.get("cut")
        if not declared:
            continue
        # Compare the segment identity only. The `_vN` on a timeline is a render
        # version and legitimately runs ahead of the cut's, so pinning the whole
        # stem would fail every re-render; what may never differ is which
        # chapter and unit range the file is about.
        mine = re.sub(r"_timeline(_v\d+)?$", "", path.stem)
        theirs = re.sub(r"_cut(_v\d+)?$", "", Path(declared).stem)
        if mine != theirs:
            errors.append(
                f"{path.name}: is the timeline of {Path(declared).name} — a "
                f"mislabeled artifact feeds the wrong segment's review console. "
                f"It belongs under {theirs}_timeline*.yaml"
            )
    return errors


def docs_dir_for(path: Path) -> Path:
    """Consoles live beside the work that owns the cut.

    Accelerando's movie directory has no work.yaml, so its consoles stay in
    the repo `docs/`. A workbook's consoles are `works/<id>/docs/`.
    """
    resolved = path.resolve()
    for parent in resolved.parents:
        if parent.name == "movie" and (parent.parent / "work.yaml").is_file():
            return parent.parent / "docs"
    return ROOT / "docs"


def buckets_pair_for(master_path: Path) -> tuple[Path, Path] | None:
    match = re.search(r"ch(\d+)", master_path.name)
    if not match:
        return None
    nn = f"{int(match.group(1)):02d}"
    return (
        docs_dir_for(master_path) / f"ch{nn}_buckets_color.html",
        master_path.parent / f"ch{nn}_buckets_v1.yaml",
    )


def tip_cuts_from_master(master_path: Path) -> list[tuple[Path, Path]]:
    """Return (html_path, cut_path) pairs for each tip segment."""
    doc = yaml.safe_load(master_path.read_text())
    pairs: list[tuple[Path, Path]] = []
    for seg in doc.get("segments") or []:
        rel = seg.get("cut")
        if not rel:
            continue
        cut_path = Path(rel) if Path(rel).is_absolute() else ROOT / rel
        html_path = docs_dir_for(cut_path) / (cut_path.stem + ".html")
        pairs.append((html_path, cut_path))
    return pairs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--buckets-html",
        type=Path,
        default=ROOT / "docs" / "ch01_buckets_color.html",
    )
    ap.add_argument(
        "--buckets-yaml",
        type=Path,
        default=ROOT / "movie" / "ch01_buckets_v1.yaml",
    )
    ap.add_argument(
        "--master",
        type=Path,
        action="append",
        default=None,
        help="Tip master YAML (repeatable). Default: ch01_master + ch02_master if present.",
    )
    args = ap.parse_args()
    errors: list[str] = []
    errors.extend(check_artifact_labels())

    masters = args.master
    if not masters:
        errors.extend(check_buckets(args.buckets_html, args.buckets_yaml))
        masters = []
        for rel in ("movie/ch01_master.yaml", "movie/ch02_master.yaml"):
            p = ROOT / rel
            if p.is_file():
                masters.append(p)
    for master in masters:
        if args.master:
            pair = buckets_pair_for(
                master if Path(master).is_absolute() else ROOT / master
            )
            if pair is not None:
                errors.extend(check_buckets(*pair))
        master_path = master if Path(master).is_absolute() else ROOT / master
        if not master_path.is_file():
            errors.append(f"missing master {master_path}")
            continue
        for html_path, cut_path in tip_cuts_from_master(master_path):
            if not cut_path.is_file():
                errors.append(f"master {master_path.name}: missing cut {cut_path}")
                continue
            errors.extend(check_cut_html(html_path, cut_path))

    if errors:
        print("FAIL review consoles:", file=sys.stderr)
        for e in errors[:40]:
            print(f"  - {e}", file=sys.stderr)
        if len(errors) > 40:
            print(f"  … +{len(errors) - 40} more", file=sys.stderr)
        return 1
    print("PASS review consoles")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
