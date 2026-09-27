#!/usr/bin/env python3
"""Gate: every image after a scene's anchor must be a measured derivation of it.

Why this exists: D16 (one image, once) multiplied the number of stills a chapter
needs. The old way of getting a second angle was another text-to-image roll of
the same sentence, so each angle re-invented the room — and the thinner the
description, the more the generator invented. This gate enforces the derivation
contract in `scripts/derivation.py`:

  - the scene's look is declared once in a scene lock card (with its invented
    parts labelled), not re-guessed per image;
  - one anchor per scene (further anchors must say why the moment changed);
  - every other plate names the anchor it derives from and an operator from the
    closed vocabulary, and carries the anchor still as a reference image;
  - the DELIVERED pixels are measured against the anchor — illumination and
    palette continuity per operator class, and face geometry consistent with the
    operator declared. Prompt text is a request, never a guarantee.

Usage:
  python3 scripts/validate_plate_derivation.py \
      --plates movie/ch03_plates.yaml --locks movie/ch03_scene_locks.yaml
  python3 scripts/validate_plate_derivation.py --master movie/ch03_master.yaml
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

import yaml

from derivation import (
    OPERATORS,
    SCENE_LOCK_FIELDS,
    biggest_face_fraction,
    drift,
    drift_verdict,
    face_verdict,
    foreign_nouns,
    illumination,
    scene_vocabulary,
)
from validate_plates import detect_faces, resolve_still

ROOT = Path(__file__).resolve().parents[1]


def load_locks(path: Path) -> tuple[dict[str, dict], list[str]]:
    doc = yaml.safe_load(path.read_text())
    scenes = doc.get("scenes") if isinstance(doc, dict) else None
    if not scenes:
        return {}, [f"{path.name}: no scenes — expected a `scenes:` list"]
    locks: dict[str, dict] = {}
    errors: list[str] = []
    for lock in scenes:
        sid = lock.get("id")
        if not sid:
            errors.append(f"{path.name}: a scene lock has no id")
            continue
        missing = [k for k in SCENE_LOCK_FIELDS if k not in lock]
        if missing:
            errors.append(
                f"scene {sid}: lock card missing {', '.join(missing)} — the "
                f"place must be harvested once, in full, before any image of it "
                f"(R-P8); `invented` may be empty but must be present so "
                f"unstated look decisions are labelled, never silent"
            )
        locks[sid] = lock
    return locks, errors


def used_plate_ids(master_path: Path) -> tuple[set[str], Path | None]:
    doc = yaml.safe_load(master_path.read_text())
    ids: set[str] = set()
    plates_rel: Path | None = None
    for seg in doc.get("segments") or []:
        cut_rel = seg.get("cut")
        if not cut_rel or not (ROOT / cut_rel).is_file():
            continue
        cut = yaml.safe_load((ROOT / cut_rel).read_text())
        if cut.get("plates") and plates_rel is None:
            plates_rel = ROOT / cut["plates"]
        for sh in cut.get("shots") or []:
            if sh.get("plate_id"):
                ids.add(sh["plate_id"])
    return ids, plates_rel


def check(
    plates_path: Path,
    locks_path: Path,
    only_ids: set[str] | None,
    require_stills: bool,
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warns: list[str] = []

    locks, lock_errors = load_locks(locks_path)
    errors.extend(lock_errors)

    pkg = yaml.safe_load(plates_path.read_text())
    plates = [
        p
        for p in (pkg.get("plates") or [])
        if only_ids is None or p.get("id") in only_ids
    ]
    by_id = {p["id"]: p for p in (pkg.get("plates") or [])}

    legacy = [
        p["id"]
        for p in plates
        if not p.get("anchor") and not p.get("derived_from")
    ]
    if legacy:
        errors.append(
            f"{len(legacy)} plate(s) are neither an anchor nor a derivation "
            f"(e.g. {', '.join(sorted(legacy)[:5])}"
            f"{'…' if len(legacy) > 5 else ''}) — independent text rolls of the "
            f"same scene re-invent the place (R-P2); declare one anchor per "
            f"scene and derive the rest from it"
        )

    anchors_by_scene: dict[str, list[str]] = defaultdict(list)
    for p in plates:
        if p.get("anchor"):
            anchors_by_scene[str(p.get("scene"))].append(p["id"])

    for scene, ids in sorted(anchors_by_scene.items()):
        if scene not in locks:
            errors.append(
                f"anchor {ids[0]}: scene {scene!r} has no lock card in "
                f"{locks_path.name}"
            )
        for extra in sorted(ids)[1:]:
            if not str(by_id[extra].get("anchor_reason") or "").strip():
                errors.append(
                    f"anchor {extra}: scene {scene} already has anchor "
                    f"{sorted(ids)[0]} — a second anchor is only legal when the "
                    f"moment or prop state genuinely changed (D13); say so in "
                    f"`anchor_reason`, otherwise derive from the first anchor"
                )

    # (anchor, operator) may repeat only when the derivations name different
    # subjects — two `closer` shots of the same face are near-duplicate images.
    seen_ops: dict[tuple[str, str], list[str]] = defaultdict(list)
    metrics_cache: dict[str, dict] = {}
    faces_cache: dict[str, float] = {}

    def measure(pid: str) -> tuple[dict | None, float | None, str | None]:
        plate = by_id[pid]
        still, rel = resolve_still(plate)
        if still is None:
            return None, None, rel
        if pid not in metrics_cache:
            metrics_cache[pid] = illumination(still)
            w, h, faces = detect_faces(still)
            faces_cache[pid] = biggest_face_fraction((w, h), faces)
        return metrics_cache[pid], faces_cache[pid], None

    for p in plates:
        pid = p["id"]
        if p.get("anchor"):
            continue
        parent = p.get("derived_from")
        if not parent:
            continue  # already reported as legacy
        op = p.get("derivation")
        if op not in OPERATORS:
            errors.append(
                f"{pid}: derivation {op!r} is not in the operator vocabulary "
                f"({', '.join(sorted(OPERATORS))}) — a derivation may only move "
                f"the camera or the attention, never add content (R-P2)"
            )
            continue
        if parent not in by_id:
            errors.append(f"{pid}: derived_from {parent} is not in this package")
            continue
        anchor = by_id[parent]
        if not anchor.get("anchor"):
            errors.append(
                f"{pid}: derived_from {parent} is itself a derivation — drift "
                f"compounds along a chain; derive from the scene anchor"
            )
            continue
        if str(p.get("scene")) != str(anchor.get("scene")):
            errors.append(
                f"{pid}: scene {p.get('scene')!r} but its anchor {parent} is in "
                f"scene {anchor.get('scene')!r} — an image belongs to the scene "
                f"it was derived from"
            )
        refs = [str(r) for r in (p.get("reference_images") or [])]
        if str(anchor.get("still_path")) not in refs:
            errors.append(
                f"{pid}: reference_images do not include the anchor still "
                f"{anchor.get('still_path')} (have {refs or ['∅']}) — without it "
                f"the call is a fresh text roll, not a derivation of this scene"
            )
        key = (parent, op)
        seen_ops[key].append(pid)
        if len(seen_ops[key]) > 1 and not str(p.get("subject") or "").strip():
            errors.append(
                f"{pid}: {op} of {parent} already exists "
                f"({seen_ops[key][0]}) — repeat an operator only on a different "
                f"`subject`, otherwise the two images are near-duplicates"
            )

        lock = locks.get(str(anchor.get("scene"))) or {}
        if lock:
            vocab = scene_vocabulary(
                lock,
                [
                    str(anchor.get("description_text") or ""),
                    str(anchor.get("stages_phrase") or ""),
                    str(p.get("description_text") or ""),
                    str(p.get("subject") or ""),
                ],
            )
            unknown = foreign_nouns(str(p.get("prompt") or ""), vocab)
            if unknown:
                warns.append(
                    f"WARN {pid}: prompt names {', '.join(unknown[:6])}"
                    f"{'…' if len(unknown) > 6 else ''} — not in the scene's "
                    f"lock card or source text; if it is new content this is a "
                    f"claim (D10/R-P5), not a derivation"
                )

        a_metrics, a_face, a_missing = measure(parent)
        d_metrics, d_face, d_missing = measure(pid)
        if a_missing or d_missing:
            missing = a_missing or d_missing
            if require_stills:
                errors.append(f"{pid}: missing still {missing} — cannot measure drift")
            continue
        measured = drift(a_metrics, d_metrics)
        verdict = drift_verdict(op, measured)
        if verdict:
            errors.append(
                f"{pid} ({op} of {parent}): {verdict} — regenerate from the "
                f"anchor (D15 / R-P2)"
            )
        fv = face_verdict(op, a_face, d_face)
        if fv:
            errors.append(f"{pid} ({op} of {parent}): {fv}")

    scenes_with_plates = {str(p.get("scene")) for p in plates if p.get("scene")}
    for scene in sorted(scenes_with_plates):
        if scene not in anchors_by_scene and scene in locks:
            errors.append(
                f"scene {scene}: plates exist but no anchor is declared — the "
                f"first image of a scene is its anchor (R-P2)"
            )

    print(
        f"derivation: plates={len(plates)} scenes={len(scenes_with_plates)} "
        f"anchors={sum(len(v) for v in anchors_by_scene.values())} "
        f"derivations={sum(1 for p in plates if p.get('derived_from'))} "
        f"locks={len(locks)}"
    )
    return errors, warns


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--plates", type=Path)
    ap.add_argument("--locks", type=Path)
    ap.add_argument("--master", type=Path, help="Gate only the plates the tip uses")
    ap.add_argument(
        "--require-stills",
        action="store_true",
        help="Fail when a gated plate has no delivered still (production runs)",
    )
    args = ap.parse_args()

    only_ids: set[str] | None = None
    plates_path = args.plates
    if args.master:
        master = args.master if args.master.is_absolute() else ROOT / args.master
        if not master.is_file():
            print(f"FAIL: master not found: {master}", file=sys.stderr)
            return 1
        only_ids, from_master = used_plate_ids(master)
        plates_path = plates_path or from_master
    if not plates_path:
        print("FAIL: pass --plates or --master", file=sys.stderr)
        return 2
    plates_path = plates_path if plates_path.is_absolute() else ROOT / plates_path
    if not plates_path.is_file():
        print(f"FAIL: plates not found: {plates_path}", file=sys.stderr)
        return 1

    locks_path = args.locks
    if locks_path is None:
        stem = plates_path.name.split("_plates")[0]
        locks_path = plates_path.parent / f"{stem}_scene_locks.yaml"
    locks_path = locks_path if locks_path.is_absolute() else ROOT / locks_path
    if not locks_path.is_file():
        print(
            f"FAIL: no scene lock cards at {locks_path} — harvest the place once "
            f"per scene (place, layout, light, time, cast, props, palette, "
            f"invented) before generating any image of it (R-P8)",
            file=sys.stderr,
        )
        return 1

    errors, warns = check(
        plates_path, locks_path, only_ids, args.require_stills
    )
    for w in warns:
        print(w)
    if errors:
        print(f"FAIL plate derivation ({len(errors)}):")
        for e in errors:
            print(f"  - {e}")
        return 1
    print(f"PASS plate derivation ({plates_path.name})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
