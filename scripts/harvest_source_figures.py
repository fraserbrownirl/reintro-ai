#!/usr/bin/env python3
"""Render the pictures a published chapter already draws, and seat them in the cut.

The story page marks a screen (a device card, a chart, a figure) between the
paragraphs that talk about it. This renders that markup with the page's own
CSS and, when a cut already uses a generated still for those words, puts the
rendered screen there instead. One screen, once (P13, D16).

Usage:
  python3 scripts/harvest_source_figures.py --chapter 1 --work snowmoon1
  python3 scripts/harvest_source_figures.py --chapter 1 --work snowmoon1 --no-place
"""

from __future__ import annotations

import argparse
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

import yaml

from source_figures import (
    CHROME,
    ROOT,
    assign_units,
    extract_figures,
    page_styles,
    plate_record,
    render_html,
    seat_cut,
)
from workroot import add_work_argument, resolve_work


def chapter_html(work, chapter: int) -> Path:
    return work.root / "source" / f"chapter-{chapter}.html"


def origin_of(work, chapter: int) -> str:
    spec = work.spec()
    chapters = spec.get("chapters") or {}
    entry = chapters.get(chapter) or chapters.get(str(chapter)) or {}
    return str(entry.get("origin") or "")


def ensure_html(work, chapter: int) -> Path | None:
    path = chapter_html(work, chapter)
    if path.is_file():
        return path
    origin = origin_of(work, chapter)
    if not origin:
        return None
    req = urllib.request.Request(origin, headers={"User-Agent": "reintro-ai"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        text = resp.read().decode("utf-8", errors="replace")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"cached {path} from {origin}")
    return path


def render_still(figure_html: str, styles: str, dest: Path) -> None:
    if not CHROME.is_file():
        raise SystemExit(f"need Chrome to render a source screen: {CHROME}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()
    with tempfile.TemporaryDirectory(prefix="source-fig-") as tmp:
        page = Path(tmp) / "screen.html"
        page.write_text(render_html(figure_html, styles), encoding="utf-8")
        profile = Path(tmp) / "profile"
        proc = subprocess.Popen(
            [
                str(CHROME),
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-background-networking",
                "--disable-component-update",
                "--disable-sync",
                "--hide-scrollbars",
                "--force-device-scale-factor=1",
                f"--user-data-dir={profile}",
                "--window-size=1280,720",
                f"--screenshot={dest}",
                page.as_uri(),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        # Chrome writes the screenshot and then may stay up on its own updater.
        # The file is the result; the process is not.
        deadline = time.time() + 25
        while time.time() < deadline:
            if dest.is_file() and dest.stat().st_size > 32:
                break
            if proc.poll() is not None:
                break
            time.sleep(0.2)
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    if not dest.is_file() or dest.stat().st_size < 32:
        raise SystemExit(f"Chrome wrote no screen to {dest}")


def pinned_cuts(work, chapter: int) -> list[Path]:
    master = work.root / "movie" / f"ch{chapter:02d}_master.yaml"
    if not master.is_file():
        return []
    doc = yaml.safe_load(master.read_text()) or {}
    out = []
    for seg in doc.get("segments") or []:
        rel = seg.get("cut")
        if rel and (ROOT / rel).is_file():
            out.append(ROOT / rel)
    return out


def public_figure(fig: dict, still_path: str) -> dict:
    """Manifest row. The markup stays in the cached HTML, not in this file."""
    row = {
        "plate_id": fig["plate_id"],
        "figure_index": fig["figure_index"],
        "kind": fig["kind"],
        "text": fig["text"],
        "before": fig["before"],
        "still_path": still_path,
        "units": list(fig.get("units") or []),
        "unit_texts": list(fig.get("unit_texts") or []),
        "source_unit_n": fig.get("source_unit_n"),
    }
    if fig.get("same_as"):
        row["same_as"] = fig["same_as"]
    return row


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    add_work_argument(ap)
    ap.add_argument("--chapter", type=int, required=True)
    ap.add_argument(
        "--no-place",
        action="store_true",
        help="Render and record the screens, but leave the cut alone",
    )
    args = ap.parse_args()
    work = resolve_work(args.work)
    nn = f"{args.chapter:02d}"
    html_path = ensure_html(work, args.chapter)
    manifest_path = work.root / "data" / f"source_figures_ch{nn}.yaml"
    plates_path = work.root / "movie" / f"ch{nn}_source_figures.yaml"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    plates_path.parent.mkdir(parents=True, exist_ok=True)

    if html_path is None:
        empty = {"chapter": args.chapter, "source_html": None, "figures": []}
        manifest_path.write_text(
            yaml.safe_dump(empty, sort_keys=False, allow_unicode=True), encoding="utf-8"
        )
        plates_path.write_text(
            yaml.safe_dump({"plates": []}, sort_keys=False), encoding="utf-8"
        )
        print(f"no published page — {manifest_path.name} has no screens")
        return 0

    html = html_path.read_text(encoding="utf-8")
    figures = extract_figures(html)
    styles = page_styles(html)
    still_root = work.still_root(args.chapter)
    buckets_path = work.root / "movie" / f"ch{nn}_buckets_v1.yaml"
    units: list[dict] = []
    if buckets_path.is_file():
        units = (yaml.safe_load(buckets_path.read_text()) or {}).get("units") or []
        assign_units(figures, units)

    import hashlib

    rows = []
    plates = []
    rendered: dict[str, str] = {}
    for fig in figures:
        rel = f"{still_root}/{fig['plate_id']}.png"
        dest = ROOT / rel
        render_still(fig["html"], styles, dest)
        digest = hashlib.sha256(dest.read_bytes()).hexdigest()
        prior = rendered.get(digest)
        if prior:
            fig["same_as"] = prior
            fig["plate_id"] = prior
            dest.unlink()
            print(f"rendered duplicate of {prior} — same screen, shown once")
        else:
            rendered[digest] = fig["plate_id"]
            plates.append(plate_record(fig, rel, units))
            print(f"rendered {fig['plate_id']} ← {fig['kind']} ({dest.stat().st_size} bytes)")
        rows.append(public_figure(fig, rel if not prior else f"{still_root}/{prior}.png"))

    manifest = {
        "chapter": args.chapter,
        "source_html": str(html_path.relative_to(work.root)),
        "figures": rows,
    }
    manifest_path.write_text(
        yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True, width=100),
        encoding="utf-8",
    )
    plates_path.write_text(
        yaml.safe_dump(
            {"package_id": f"{work.id}_ch{nn}_source_figures", "plates": plates},
            sort_keys=False,
            allow_unicode=True,
            width=100,
        ),
        encoding="utf-8",
    )
    print(f"wrote {manifest_path} figures={len(rows)}")

    if args.no_place or not rows:
        return 0
    by_id = {p["id"]: p for p in plates}
    # Generated plates stay in the chapter package; seating needs both.
    chapter_plates = work.root / "movie" / f"ch{nn}_plates.yaml"
    if chapter_plates.is_file():
        pkg = yaml.safe_load(chapter_plates.read_text()) or {}
        for plate in pkg.get("plates") or []:
            by_id.setdefault(plate["id"], plate)
    placed = 0
    seen: set[str] = set()
    for cut_path in pinned_cuts(work, args.chapter):
        cut = yaml.safe_load(cut_path.read_text())
        if seat_cut(cut, by_id, rows, seen):
            cut_path.write_text(
                yaml.safe_dump(cut, sort_keys=False, allow_unicode=True, width=100),
                encoding="utf-8",
            )
            placed += 1
            print(f"seated screens in {cut_path.relative_to(ROOT)}")
    if pinned_cuts(work, args.chapter) and placed == 0:
        print("cuts already show the rendered screens")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
