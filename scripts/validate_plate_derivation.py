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
    arrival_body_errors,
    biggest_face_fraction,
    drift,
    drift_verdict,
    face_verdict,
    foreign_nouns,
    illumination,
    layout_pasted,
    prompt_poison_matches,
    scene_vocabulary,
    subject_grounding_error,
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
        if not p.get("anchor")
        and not p.get("derived_from")
        and p.get("screen") is not True
        and (p.get("inventory_kind") or "") not in {"source_figure"}
    ]
    if legacy:
        errors.append(
            f"{len(legacy)} plate(s) are neither an anchor nor a derivation "
            f"(e.g. {', '.join(sorted(legacy)[:5])}"
            f"{'…' if len(legacy) > 5 else ''}) — independent text rolls of the "
            f"same scene re-invent the place (R-P2); declare one anchor per "
            f"scene and derive the rest from it"
        )

    # The layout is every later action in the scene. A prompt that pastes it
    # asks one sentence's still to stage the others (hands up, a person who
    # has not entered). A person who arrives is the still of that entrance;
    # a later image of them whose first reference is an earlier photograph
    # is a second person.
    all_plates = list(by_id.values())
    for plate in plates:
        lock = locks.get(str(plate.get("scene"))) or {}
        prompt_text = str(plate.get("prompt") or "")
        if layout_pasted(prompt_text, str(lock.get("layout") or "")):
            errors.append(
                f"{plate['id']}: prompt pastes the scene layout — that asks "
                f"this still to stage the scene's other actions on a sentence "
                f"that does not name them (R-P2 / class 24)"
            )
        poison = prompt_poison_matches(prompt_text)
        if poison:
            errors.append(
                f"{plate['id']}: prompt carries governance or absence prose "
                f"({', '.join(repr(p) for p in poison[:3])}) — prompts must "
                f"render positive visual clauses only (R-P2)"
            )
    errors.extend(arrival_body_errors(all_plates, locks, only_ids))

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

    # A new moment is still the same place. anchor_reason does not license a
    # fresh text roll — that is how one field becomes a nightclub, a coast,
    # and a colosseum. Every later image names the scene's first anchor still.
    # A rendered page (P13) is the words on the device, not a photograph of the
    # locked place, so it is not a fresh roll of that place.
    # A source figure is the published page, not a camera on the lock.
    # A supplemental still is still a camera on the lock: labeling it a
    # spectacle does not excuse it from having the anchor as a parent.
    skip_kinds = {"source_figure"}
    for scene, ids in sorted(anchors_by_scene.items()):
        roots = [
            by_id[i]
            for i in ids
            if (by_id[i].get("inventory_kind") or "") not in skip_kinds
        ]
        if not roots:
            continue
        root = min(roots, key=lambda p: (int(p.get("source_unit_n") or 10**9), p["id"]))
        root_still = str(root.get("still_path") or "")
        if not root_still:
            continue
        for p in plates:
            if str(p.get("scene")) != scene or p["id"] == root["id"]:
                continue
            if (p.get("inventory_kind") or "") in skip_kinds or p.get("screen") is True:
                continue
            refs = [str(r) for r in (p.get("reference_images") or [])]
            if root_still not in refs:
                errors.append(
                    f"{p['id']}: scene {scene} opens on {root['id']} but this "
                    f"still was not generated from it — a new moment stays in "
                    f"that place; reference_images must include {root_still} "
                    f"(R-P2 / class 24)"
                )

    # (anchor, operator) may repeat only when the derivations name different
    # subjects — two `closer` shots of the same face are near-duplicate images.
    roots_by_scene: dict[str, dict] = {}
    for scene, ids in anchors_by_scene.items():
        roots = [
            by_id[i]
            for i in ids
            if (by_id[i].get("inventory_kind") or "") not in skip_kinds
            and by_id[i].get("screen") is not True
        ]
        if roots:
            roots_by_scene[scene] = min(
                roots, key=lambda p: (int(p.get("source_unit_n") or 10**9), p["id"])
            )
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
            # A second anchor is a new moment, not a new place. The reason
            # says what changed; the pixels still have to be that room.
            # Measuring only `derived_from` plates is how a snow street and a
            # dry street, or a foil classroom and a different wrecked school,
            # both ship as anchors.
            root = roots_by_scene.get(str(p.get("scene")))
            if root is None or pid == root["id"]:
                continue
            if (p.get("inventory_kind") or "") in skip_kinds or p.get("screen") is True:
                continue
            a_metrics, _a_face, a_missing = measure(root["id"])
            d_metrics, _d_face, d_missing = measure(pid)
            if a_missing or d_missing:
                if require_stills:
                    errors.append(
                        f"{pid}: missing still {a_missing or d_missing} — "
                        "cannot measure a later anchor against the scene's first still"
                    )
                continue
            verdict = drift_verdict("wider", drift(a_metrics, d_metrics))
            if verdict:
                errors.append(
                    f"{pid} (later anchor of {root['id']}): {verdict} — "
                    "a new moment stays in that place; regenerate from the "
                    "first still (R-P2 / class 24)"
                )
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
            if op == "ots" and len(lock.get("cast") or []) < 2:
                errors.append(
                    f"{pid}: declared `ots` (over-the-shoulder) on a "
                    f"single-person scene (cast={lock.get('cast') or []}) — "
                    f"ots spawns an extra body; use closer or orbit onto a prop (R-P2)"
                )
            subj_err = subject_grounding_error(p, anchor, lock)
            if subj_err:
                errors.append(f"{pid}: {subj_err}")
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
        fv = face_verdict(op, a_face, d_face, subject=str(p.get("subject") or ""))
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
