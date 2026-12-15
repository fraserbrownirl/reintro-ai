#!/usr/bin/env python3
"""Publish a chapter into an immutable version directory.

The scratch trees (data/, movie/, out/) stay where the rail writes them. A
finished chapter is copied here and never written again:

    <work>/chapters/ch01/CURRENT
    <work>/chapters/ch01/v1/chapter.mp4
    <work>/chapters/ch01/v1/master.yaml
    <work>/chapters/ch01/v1/cuts/s001-022.yaml
    <work>/chapters/ch01/v1/consoles/s001-022.html
    <work>/chapters/ch01/v1/stills/

The next director pass gets the next directory. Publishing a version that
already exists fails.

Usage:
  python3 scripts/publish_chapter.py --master movie/ch01_master.yaml
  python3 scripts/publish_chapter.py --master works/snowmoon1/movie/ch01_master.yaml
"""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def work_root_from_master(master: Path) -> Path:
    rel = master.resolve().relative_to(ROOT.resolve())
    if len(rel.parts) >= 2 and rel.parts[0] == "works":
        return ROOT / "works" / rel.parts[1]
    return ROOT


def chapter_number(doc: dict, master: Path) -> int:
    if doc.get("chapter") is not None:
        return int(doc["chapter"])
    m = re.search(r"ch(\d+)", master.name)
    if not m:
        raise SystemExit(f"{master}: cannot resolve chapter")
    return int(m.group(1))


def version_dirs(chapter_dir: Path) -> list[int]:
    nums = []
    if not chapter_dir.is_dir():
        return nums
    for path in chapter_dir.iterdir():
        m = re.fullmatch(r"v(\d+)", path.name)
        if path.is_dir() and m:
            nums.append(int(m.group(1)))
    return sorted(nums)


def next_version(chapter_dir: Path) -> str:
    nums = version_dirs(chapter_dir)
    return f"v{nums[-1] + 1 if nums else 1}"


def span_name(unit_range: list) -> str:
    lo, hi = int(unit_range[0]), int(unit_range[1])
    return f"s{lo:03d}-{hi:03d}"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def resolve_under(root: Path, rel: str) -> Path:
    path = Path(rel)
    if path.is_absolute():
        return path
    candidate = root / rel
    if candidate.exists() or not (ROOT / rel).exists():
        return candidate
    return ROOT / rel


def copy_file(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)


def publish(
    master_path: Path,
    version: str | None,
    preserve: str | None,
    work: Path | None = None,
) -> int:
    doc = yaml.safe_load(master_path.read_text())
    work = work or work_root_from_master(master_path)
    chapter = chapter_number(doc, master_path)
    chapter_dir = work / "chapters" / f"ch{chapter:02d}"
    version = version or next_version(chapter_dir)
    if not re.fullmatch(r"v\d+", version):
        print(f"FAIL: version {version!r} is not vN", file=sys.stderr)
        return 2
    dest = chapter_dir / version
    if dest.exists():
        print(
            f"FAIL: {dest} already exists — a chapter version is immutable"
        )
        return 1

    preserved_hash = None
    if preserve:
        kept = chapter_dir / preserve / "chapter.mp4"
        if not kept.is_file():
            print(f"FAIL: nothing to preserve at {kept}", file=sys.stderr)
            return 2
        preserved_hash = sha256(kept)

    out_rel = doc.get("out")
    if not out_rel:
        print(f"FAIL: {master_path}: no out", file=sys.stderr)
        return 2
    movie = resolve_under(work, str(out_rel))
    if not movie.is_file():
        print(f"FAIL: missing movie {movie}", file=sys.stderr)
        return 1

    dest.mkdir(parents=True)
    copy_file(movie, dest / "chapter.mp4")

    published_segments = []
    for seg in doc.get("segments") or []:
        name = span_name(seg.get("unit_range") or [0, 0])
        cut_src = resolve_under(work, str(seg["cut"]))
        if cut_src.is_file():
            copy_file(cut_src, dest / "cuts" / f"{name}.yaml")
        anim = seg.get("animatic")
        if anim:
            anim_src = resolve_under(work, str(anim))
            if anim_src.is_file():
                copy_file(anim_src, dest / "cuts" / f"{name}.mp4")
        html = work / "docs" / f"{cut_src.stem}.html"
        if html.is_file():
            copy_file(html, dest / "consoles" / f"{name}.html")
        published_segments.append(
            {
                "id": seg.get("id"),
                "unit_range": seg.get("unit_range"),
                "cut": f"cuts/{name}.yaml",
                "animatic": f"cuts/{name}.mp4",
            }
        )
        if cut_src.is_file():
            _copy_stills(cut_src, dest / "stills", work)

    published = {
        "chapter": chapter,
        "version": version,
        "out": "chapter.mp4",
        "source_master": str(master_path.resolve().relative_to(ROOT.resolve())),
        "segments": published_segments,
    }
    (dest / "master.yaml").write_text(yaml.safe_dump(published, sort_keys=False))
    (chapter_dir / "CURRENT").write_text(version + "\n")

    if preserved_hash is not None:
        kept = chapter_dir / preserve / "chapter.mp4"
        if sha256(kept) != preserved_hash:
            print(f"FAIL: publishing {version} changed {preserve}", file=sys.stderr)
            return 1
        print(f"preserved {preserve} ({preserved_hash[:12]})")

    try:
        shown = dest.relative_to(ROOT)
    except ValueError:
        shown = dest
    print(f"published {shown}")
    return 0


def _copy_stills(cut_path: Path, stills_dir: Path, work: Path) -> None:
    cut = yaml.safe_load(cut_path.read_text()) or {}
    plates_rel = cut.get("plates")
    if not plates_rel:
        return
    plates_path = resolve_under(work, str(plates_rel))
    if not plates_path.is_file():
        return
    plates = {
        p.get("id"): p
        for p in (yaml.safe_load(plates_path.read_text()).get("plates") or [])
    }
    for shot in cut.get("shots") or []:
        plate = plates.get(shot.get("plate_id")) or {}
        rel = plate.get("still_path")
        if not rel:
            continue
        src = resolve_under(work, str(rel))
        if src.is_file():
            copy_file(src, stills_dir / src.name)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--master", type=Path, required=True)
    ap.add_argument(
        "--version",
        help="Publish this vN. Default is one higher than the directories present.",
    )
    ap.add_argument(
        "--preserve",
        help="After publishing, fail if this existing version's chapter.mp4 changed.",
    )
    ap.add_argument(
        "--work-root",
        type=Path,
        help="Override the work root. Cases use this so a fixture does not publish into the repo.",
    )
    args = ap.parse_args()
    master = args.master if args.master.is_absolute() else ROOT / args.master
    if not master.is_file():
        print(f"FAIL: master not found: {master}", file=sys.stderr)
        return 1
    work = None
    if args.work_root:
        work = args.work_root if args.work_root.is_absolute() else ROOT / args.work_root
    if work is not None and "cases" in work.resolve().relative_to(ROOT.resolve()).parts:
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp) / "work"
            shutil.copytree(work, scratch)
            return publish(master, args.version, args.preserve, scratch)
    return publish(master, args.version, args.preserve, work)


if __name__ == "__main__":
    raise SystemExit(main())
