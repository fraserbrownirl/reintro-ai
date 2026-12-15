#!/usr/bin/env python3
"""Gate: a screen the published page draws is the still, rendered from that page.

Usage:
  python3 scripts/validate_source_figures.py --chapter 1 --work snowmoon1
  python3 scripts/validate_source_figures.py --html page.html --plates plates.yaml
"""

from __future__ import annotations

import argparse
from pathlib import Path

import yaml

from source_figures import (
    ROOT,
    contrast_errors,
    extract_figures,
    ink_errors,
    render_errors,
    screen_errors,
)
from workroot import add_work_argument, resolve_work


def _load_plates(path: Path) -> list[dict]:
    doc = yaml.safe_load(path.read_text()) or {}
    return list(doc.get("plates") or [])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    add_work_argument(ap)
    ap.add_argument("--chapter", type=int)
    ap.add_argument("--html", type=Path)
    ap.add_argument("--plates", type=Path)
    ap.add_argument(
        "--contrast-fixture",
        help="dark,light luminance 0-255. Proves faint type fails without a still.",
    )
    ap.add_argument(
        "--ink-fixture",
        help="Glyph height in pixels. Proves tiny type fails without a still.",
    )
    args = ap.parse_args()

    if args.contrast_fixture:
        dark_s, light_s = args.contrast_fixture.split(",")
        errors = contrast_errors(float(dark_s), float(light_s))
        if errors:
            print("FAIL source figures:")
            for err in errors:
                print(f"  - {err}")
            return 1
        print("PASS source figures (contrast fixture)")
        return 0
    if args.ink_fixture:
        errors = ink_errors(float(args.ink_fixture))
        if errors:
            print("FAIL source figures:")
            for err in errors:
                print(f"  - {err}")
            return 1
        print("PASS source figures (ink fixture)")
        return 0

    if args.html or args.plates:
        if not args.html or not args.plates:
            raise SystemExit("pass both --html and --plates")
        html_path = args.html if args.html.is_absolute() else ROOT / args.html
        plates_path = args.plates if args.plates.is_absolute() else ROOT / args.plates
        figures = extract_figures(html_path.read_text(encoding="utf-8"))
        errors = render_errors(figures, _load_plates(plates_path))
        if errors:
            print(f"FAIL source figures ({len(errors)}):")
            for err in errors:
                print(f"  - {err}")
            return 1
        print(f"PASS source figures ({len(figures)} screen(s))")
        return 0

    if args.chapter is None:
        raise SystemExit("pass --chapter or --html and --plates")

    work = resolve_work(args.work)
    nn = f"{args.chapter:02d}"
    html_path = work.root / "source" / f"chapter-{args.chapter}.html"
    manifest_path = work.root / "data" / f"source_figures_ch{nn}.yaml"
    plates_path = work.root / "movie" / f"ch{nn}_source_figures.yaml"
    spec = work.spec()
    chapters = spec.get("chapters") or {}
    entry = chapters.get(args.chapter) or chapters.get(str(args.chapter)) or {}
    origin = entry.get("origin") or ""

    if not html_path.is_file() and not origin:
        print("PASS source figures (no published page)")
        return 0
    if not manifest_path.is_file() or not plates_path.is_file():
        print("FAIL source figures: published page has not been harvested")
        print("  - run harvest_source_figures.py to render the screens the page draws")
        return 1

    figures = extract_figures(html_path.read_text(encoding="utf-8")) if html_path.is_file() else []
    manifest = yaml.safe_load(manifest_path.read_text()) or {}
    recorded = manifest.get("figures") or []
    errors: list[str] = []
    if len(recorded) != len(figures):
        errors.append(
            f"page draws {len(figures)} screen(s) but {manifest_path.name} "
            f"records {len(recorded)} — re-run the harvest"
        )
    errors.extend(render_errors(recorded, _load_plates(plates_path)))

    master = work.root / "movie" / f"ch{nn}_master.yaml"
    chapter_plates = work.root / "movie" / f"ch{nn}_plates.yaml"
    if master.is_file() and recorded and any(f.get("units") for f in recorded):
        plates: dict[str, dict] = {}
        if chapter_plates.is_file():
            for plate in _load_plates(chapter_plates):
                plates[plate["id"]] = plate
        for plate in _load_plates(plates_path):
            plates[plate["id"]] = plate
        doc = yaml.safe_load(master.read_text()) or {}
        for seg in doc.get("segments") or []:
            rel = seg.get("cut")
            if not rel or not (ROOT / rel).is_file():
                continue
            cut = yaml.safe_load((ROOT / rel).read_text())
            for err in screen_errors(cut, plates, manifest):
                errors.append(f"{seg.get('id')}: {err}")

    if errors:
        print(f"FAIL source figures ({len(errors)}):")
        for err in errors:
            print(f"  - {err}")
        return 1
    print(f"PASS source figures ({len(figures)} screen(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
