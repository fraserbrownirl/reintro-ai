#!/usr/bin/env python3
"""Derive named-character reference paths for plate records.

Derivations inherit character refs from the anchor only; scene-lock layout and
derivation prompts still name cast members the anchor never carried into
``reference_images``. ``validate_plate_provenance`` checks the same names — this
module keeps derivation authoring and the gate aligned.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]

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


def plate_text_blob(plate: dict) -> str:
    return " ".join(
        [
            str(plate.get("stages_phrase") or ""),
            str(plate.get("description_text") or ""),
            str(plate.get("prompt") or ""),
        ]
    ).lower()


def named_chars_in_text(text: str) -> list[str]:
    found: list[str] = []
    lower = text.lower()
    for name in NAMED_REF_CHARS:
        if re.search(rf"\b{re.escape(name)}\b|{re.escape(name)}'s", lower):
            found.append(name)
    return found


def canonical_ref_path(name: str, root: Path = ROOT) -> str | None:
    ref_dir = root / "refs" / name
    if not ref_dir.is_dir():
        return None
    for candidate in (ref_dir / "canonical.png", ref_dir / "canonical.jpg"):
        if candidate.is_file():
            return str(candidate.relative_to(root))
    return None


def ref_paths_for_names(names: list[str], root: Path = ROOT) -> list[str]:
    out: list[str] = []
    for name in names:
        path = canonical_ref_path(name, root)
        if path and path not in out:
            out.append(path)
    return out


def char_refs_for_derivation(
    anchor: dict,
    lock: dict | None,
    *,
    root: Path = ROOT,
) -> list[str]:
    """Character ref paths a derivation should inherit (anchor refs + lock cast)."""
    names: list[str] = []
    for ref in anchor.get("reference_images") or []:
        ref_s = str(ref)
        for name, prefix in NAMED_REF_CHARS.items():
            if prefix.rstrip("/") in ref_s.replace("\\", "/"):
                if name not in names:
                    names.append(name)
    if lock:
        for member in lock.get("cast") or []:
            name = str(member).lower().strip()
            if name and name not in names:
                names.append(name)
    blob_names = named_chars_in_text(plate_text_blob(anchor))
    for name in blob_names:
        if name not in names:
            names.append(name)
    return ref_paths_for_names(names, root)


def merge_reference_images(plate: dict, lock: dict | None, *, root: Path = ROOT) -> list[str]:
    """Return reference_images with required character refs appended."""
    existing = [str(r) for r in (plate.get("reference_images") or [])]
    non_refs = [r for r in existing if "refs/" not in r.replace("\\", "/")]
    ref_paths = [r for r in existing if "refs/" in r.replace("\\", "/")]

    required_names = named_chars_in_text(plate_text_blob(plate))
    if lock:
        for member in lock.get("cast") or []:
            name = str(member).lower().strip()
            if name and name not in required_names:
                required_names.append(name)

    for path in ref_paths_for_names(required_names, root):
        if path not in ref_paths:
            ref_paths.append(path)

    return [*non_refs, *ref_paths]


def sync_plates_file(
    plates_path: Path,
    locks_path: Path | None = None,
    *,
    root: Path = ROOT,
    write: bool = False,
) -> tuple[int, list[str]]:
    """Patch reference_images on every plate; return (changed_count, ids)."""
    pkg = yaml.safe_load(plates_path.read_text())
    locks_by_id: dict[str, dict] = {}
    if locks_path and locks_path.is_file():
        locks_by_id = {
            s["id"]: s
            for s in (yaml.safe_load(locks_path.read_text()).get("scenes") or [])
        }

    changed: list[str] = []
    for plate in pkg.get("plates") or []:
        lock = locks_by_id.get(str(plate.get("scene") or ""))
        merged = merge_reference_images(plate, lock, root=root)
        before = [str(r) for r in (plate.get("reference_images") or [])]
        if merged != before:
            plate["reference_images"] = merged
            changed.append(str(plate["id"]))

    if write and changed:
        plates_path.write_text(yaml.safe_dump(pkg, sort_keys=False, allow_unicode=True))

    return len(changed), changed


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--plates", type=Path, required=True)
    ap.add_argument("--locks", type=Path, help="Scene locks YAML (optional)")
    ap.add_argument("--write", action="store_true", help="Write patched plates file")
    args = ap.parse_args()

    plates_path = args.plates if args.plates.is_absolute() else ROOT / args.plates
    locks_path = None
    if args.locks:
        locks_path = args.locks if args.locks.is_absolute() else ROOT / args.locks

    n, ids = sync_plates_file(plates_path, locks_path, write=args.write)
    for pid in ids:
        print(f"sync {pid}")
    print(f"{'WROTE' if args.write else 'DRY-RUN'} {n} plate(s) in {plates_path.name}")
    return 0 if n >= 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
