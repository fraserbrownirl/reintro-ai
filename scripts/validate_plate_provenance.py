#!/usr/bin/env python3
"""Hard gate: tip stills must belong to this chapter's package.

Plate ids are *not* globally unique (`plate_S10_1` exists in ch01 and ch02).
A cut that ships a still whose bytes match another chapter's same-id file, or
whose `still_path` escapes the chapter stills root, is a ship blocker — the
same class of defect as "ch02 video randomly showing ch01 pictures."

Usage:
  python3 scripts/validate_plate_provenance.py --master movie/ch02_master.yaml
  python3 scripts/validate_plate_provenance.py --plates movie/ch02_plates_auto.yaml --chapter 2
  python3 scripts/validate_plate_provenance.py --master movie/ch02_master.yaml --inventory
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHUNK = 1024 * 1024

# Character names that imply locked refs when they appear in stages_phrase /
# description_text. Wrong-chapter defaults (Manfred refs on Amber lines) are
# class 6 / harvest defects — path+bytes alone do not catch them.
NAMED_REF_CHARS = {
    "amber": "refs/amber/",
    "pierre": "refs/pierre/",
    "sadeq": "refs/sadeq/",
    "manfred": "refs/manfred/",
    "annette": "refs/annette/",
    "aineko": "refs/aineko/",
    "monica": "refs/monica/",
    "pamela": "refs/pamela/",
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            block = f.read(CHUNK)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def chapter_from_master(doc: dict) -> int:
    if doc.get("chapter") is not None:
        return int(doc["chapter"])
    pkg = str(doc.get("package_id") or "")
    m = re.search(r"ch0*(\d+)", pkg)
    if m:
        return int(m.group(1))
    raise SystemExit("cannot resolve chapter from master (need chapter: or chNN in package_id)")


def chapter_stills_roots(chapter: int, artifact_root: Path | None = None) -> list[Path]:
    """Legal still roots for this chapter (primary + any legacy tip packages).

    A workbook keeps the same relative layout under its own root
    (`works/<id>/out/chNN/stills`). Accelerando stays at the repo root.
    """
    bases = [ROOT]
    if artifact_root is not None and artifact_root.resolve() != ROOT.resolve():
        bases.insert(0, artifact_root)
    roots: list[Path] = []
    for base in bases:
        roots.append(base / "out" / f"ch{chapter:02d}" / "stills")
        # Allow chapter-scoped package dirs, e.g. out/ch02_fresh_*/stills if ever used.
        roots.extend(sorted(base.glob(f"out/ch{chapter:02d}*/stills")))
    # Dedup while preserving order
    seen: set[Path] = set()
    out: list[Path] = []
    for r in roots:
        rp = r.resolve() if r.exists() else r
        if rp in seen:
            continue
        seen.add(rp)
        out.append(r)
    return out


def foreign_stills_index(chapter: int) -> dict[str, list[Path]]:
    """Map filename → paths under other chapters' stills trees."""
    index: dict[str, list[Path]] = {}
    for d in ROOT.glob("out/ch*/stills"):
        if not d.is_dir():
            continue
        name = d.parent.name  # ch01_units_1-37 or ch02
        m = re.match(r"ch0*(\d+)", name)
        if not m:
            continue
        if int(m.group(1)) == chapter:
            continue
        for p in d.glob("plate_*.png"):
            index.setdefault(p.name, []).append(p)
    return index


def path_chapter(rel: str) -> int | None:
    m = re.search(r"(?:^|/)ch0*(\d+)", rel.replace("\\", "/"))
    return int(m.group(1)) if m else None


def load_tip_plate_ids(master: dict) -> dict[str, list[str]]:
    """plate_id → list of segment ids that use it."""
    used: dict[str, list[str]] = {}
    for seg in master.get("segments") or []:
        sid = seg.get("id") or "?"
        cut_rel = seg.get("cut")
        if not cut_rel:
            continue
        cut_path = ROOT / cut_rel
        if not cut_path.is_file():
            continue
        cut = yaml.safe_load(cut_path.read_text())
        for sh in cut.get("shots") or []:
            pid = sh.get("plate_id")
            if pid:
                used.setdefault(pid, []).append(sid)
    return used


def work_root_for(plates_path: Path) -> Path:
    """`movie/` sits directly under the work root, repo root for Accelerando."""
    root = plates_path.resolve().parent.parent
    if root == ROOT.resolve() or (root / "work.yaml").is_file():
        return root
    return ROOT


def check_plates(
    plates: list[dict],
    chapter: int,
    *,
    only_ids: set[str] | None = None,
    used_by: dict[str, list[str]] | None = None,
    artifact_root: Path | None = None,
) -> tuple[list[str], list[str]]:
    """Return (errors, advisories)."""
    errors: list[str] = []
    advisories: list[str] = []
    legal_roots = chapter_stills_roots(chapter, artifact_root)
    legal_resolved = {r.resolve() for r in legal_roots if r.exists()}
    foreign = foreign_stills_index(chapter)
    prefix = f"ch{chapter:02d}_"

    for p in plates:
        pid = p.get("id")
        if not pid:
            continue
        if only_ids is not None and pid not in only_ids:
            continue
        where = ""
        if used_by and pid in used_by:
            segs = sorted(set(used_by[pid]))
            where = f" [tip: {', '.join(segs[:3])}{'…' if len(segs) > 3 else ''}]"

        rel = str(p.get("still_path") or "")
        src_id = str(p.get("source_unit_id") or "")
        if src_id and not src_id.startswith(prefix):
            errors.append(
                f"{pid}: source_unit_id={src_id} is not chapter {chapter} "
                f"(expected prefix {prefix}){where}"
            )

        if not rel:
            errors.append(f"{pid}: missing still_path{where}")
            continue

        pc = path_chapter(rel)
        if pc is not None and pc != chapter:
            errors.append(
                f"{pid}: still_path escapes chapter {chapter} → {rel}{where}"
            )

        still = ROOT / rel
        if not still.is_file():
            errors.append(f"{pid}: missing still {rel}{where}")
            continue

        # Path must resolve under a legal chapter stills root when possible.
        try:
            still_res = still.resolve()
        except OSError:
            still_res = still
        under_legal = False
        if legal_resolved:
            under_legal = any(
                root == still_res or root in still_res.parents
                for root in legal_resolved
            )
        else:
            # No stills dir yet — path chapter marker is the only check.
            under_legal = pc == chapter or pc is None
        if legal_resolved and not under_legal:
            errors.append(
                f"{pid}: still_path not under out/ch{chapter:02d}*/stills → {rel}{where}"
            )

        # Byte-identity with another chapter's same-id file = foreign pixels.
        twins = foreign.get(f"{pid}.png") or []
        if twins:
            try:
                mine = sha256(still)
            except OSError as e:
                errors.append(f"{pid}: cannot hash {rel}: {e}{where}")
                continue
            for twin in twins:
                try:
                    if sha256(twin) == mine:
                        errors.append(
                            f"{pid}: still bytes identical to foreign-chapter "
                            f"{twin.relative_to(ROOT)} — ch{chapter:02d} tip is "
                            f"shipping another chapter's picture{where}"
                        )
                        break
                except OSError:
                    continue
            else:
                # Collision without byte match: blunt risk if path resolution ever
                # falls back by id alone across packages.
                advisories.append(
                    f"INFO id collision {pid}: also exists under "
                    f"{twins[0].relative_to(ROOT).parent} (bytes differ; "
                    f"ids are not globally unique — path must stay chapter-scoped)"
                )

        # Named character in phrase/text must pull that character's refs — never
        # a silent wrong-chapter default (ch04: Manfred refs on Amber plates).
        blob = " ".join(
            [
                str(p.get("stages_phrase") or ""),
                str(p.get("description_text") or ""),
                str(p.get("prompt") or ""),
            ]
        ).lower()
        refs = [str(r) for r in (p.get("reference_images") or [])]
        refs_joined = " ".join(refs).lower()
        for name in NAMED_REF_CHARS:
            if not re.search(rf"\b{re.escape(name)}\b|{re.escape(name)}'s", blob):
                continue
            ref_dir = ROOT / "refs" / name
            if not ref_dir.is_dir():
                continue
            if f"refs/{name}/" not in refs_joined:
                errors.append(
                    f"{pid}: stages/description names {name!r} but "
                    f"reference_images omit refs/{name}/ "
                    f"(have {refs or ['∅']}) — wrong-cast refs "
                    f"(D15 / audit class 6)"
                )

    return errors, advisories


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--master", type=Path, help="Tip master YAML (preferred)")
    ap.add_argument("--plates", type=Path, help="Plates package YAML")
    ap.add_argument("--chapter", type=int, help="Chapter number (required with --plates)")
    ap.add_argument(
        "--inventory",
        action="store_true",
        help="Check every plate in the package, not only tip-used ids",
    )
    args = ap.parse_args()

    used_by: dict[str, list[str]] | None = None
    only_ids: set[str] | None = None
    chapter: int
    plates_path: Path

    if args.master:
        master_path = args.master if args.master.is_absolute() else ROOT / args.master
        if not master_path.is_file():
            print(f"FAIL: master not found: {master_path}", file=sys.stderr)
            return 1
        master = yaml.safe_load(master_path.read_text())
        chapter = args.chapter if args.chapter is not None else chapter_from_master(master)
        used_by = load_tip_plate_ids(master)
        # Plates path from first segment cut (all tip cuts should share inventory).
        plates_rel = None
        for seg in master.get("segments") or []:
            cut_rel = seg.get("cut")
            if not cut_rel:
                continue
            cut = yaml.safe_load((ROOT / cut_rel).read_text())
            plates_rel = cut.get("plates")
            if plates_rel:
                break
        if not plates_rel:
            print("FAIL: no segments[].cut.plates found in master", file=sys.stderr)
            return 1
        plates_path = ROOT / plates_rel
        if not args.inventory:
            only_ids = set(used_by)
    elif args.plates:
        plates_path = args.plates if args.plates.is_absolute() else ROOT / args.plates
        if args.chapter is None:
            m = re.search(r"ch(\d+)", plates_path.name)
            if not m:
                print("FAIL: --chapter required with --plates", file=sys.stderr)
                return 1
            chapter = int(m.group(1))
        else:
            chapter = args.chapter
    else:
        print("FAIL: pass --master or --plates", file=sys.stderr)
        return 2

    if not plates_path.is_file():
        print(f"FAIL: plates not found: {plates_path}", file=sys.stderr)
        return 1

    pkg = yaml.safe_load(plates_path.read_text())
    plates = pkg.get("plates") or []
    scope = "inventory" if only_ids is None else f"tip ({len(only_ids)} plates)"
    print(
        f"plate provenance: chapter={chapter} plates={plates_path.relative_to(ROOT)} "
        f"scope={scope}"
    )

    errors, advisories = check_plates(
        plates,
        chapter,
        only_ids=only_ids,
        used_by=used_by,
        artifact_root=work_root_for(plates_path),
    )
    for a in advisories:
        print(a)

    if errors:
        print(f"FAIL plate provenance ({len(errors)}):")
        for e in errors:
            print(f"  - {e}")
        print(
            "\nClass 27 / layer F — foreign-chapter or wrong-package still. "
            "Regenerate or replace the still under out/"
            f"ch{chapter:02d}/stills/; do not ship twin bytes from another chapter."
        )
        return 1

    print(f"PASS plate provenance (chapter {chapter})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
