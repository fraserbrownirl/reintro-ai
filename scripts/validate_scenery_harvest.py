#!/usr/bin/env python3
"""Gate: narration may author pictures, but only where it was judged to.

Opening spoken units to plate harvest is what stops the picture starving next to
prose that describes a city block per sentence — and it is also the easiest thing
in this pipeline to abuse. A keyword sweep over narration for "street|room|sky"
would produce hundreds of confident, illegitimate plates and would literalize
every metaphor in the book on the way (audit class 28). So a scenery plate has to
carry its evidence:

  - `inventory_kind: narration_scenery` and a `harvest_sheet` that exists — the
    committed judge sheet its judgment came from;
  - `stages_phrase` quoted literally from the spoken sentence (R-P3), which is
    what ties the picture to the words and gives the cut a timing target;
  - the three stageability answers written down (photographable / literal /
    scene_member), because that is the judgment and it is not generatable;
  - a `figurative_defense` whenever the staged phrase reads as idiom, market
    abstraction, simile or interior sensation (D17 watchlist);
  - membership of a locked scene, so the image joins that scene's anchor and
    derivations instead of inventing a place of its own.

Usage:
  python3 scripts/validate_scenery_harvest.py --plates movie/ch02_plates.yaml \
      --buckets movie/ch02_buckets_v1.yaml --locks movie/ch02_scene_locks.yaml
  python3 scripts/validate_scenery_harvest.py --master movie/ch02_master.yaml
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

import yaml

from scenery import (
    MIN_PHRASE_WORDS,
    SCENERY_KIND,
    TESTS,
    normalize,
    phrase_is_literal,
    watchlist_hits,
)

ROOT = Path(__file__).resolve().parents[1]


def resolve_from_master(master: Path) -> tuple[Path | None, Path | None]:
    doc = yaml.safe_load(master.read_text())
    plates = doc.get("plates")
    buckets = doc.get("buckets")
    for seg in doc.get("segments") or []:
        cut_rel = seg.get("cut")
        if not cut_rel or not (ROOT / cut_rel).is_file():
            continue
        cut = yaml.safe_load((ROOT / cut_rel).read_text())
        plates = plates or cut.get("plates")
        buckets = buckets or cut.get("buckets")
    return (
        (ROOT / plates) if plates else None,
        (ROOT / buckets) if buckets else None,
    )


def check(
    plates_path: Path, buckets_path: Path, locks_path: Path | None
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warns: list[str] = []

    units = yaml.safe_load(buckets_path.read_text())["units"]
    pkg = yaml.safe_load(plates_path.read_text())
    plates = pkg.get("plates") or []

    locks: set[str] = set()
    if locks_path and locks_path.is_file():
        locks = {
            str(s.get("id"))
            for s in (yaml.safe_load(locks_path.read_text()).get("scenes") or [])
        }

    scenery = [p for p in plates if (p.get("inventory_kind") or "") == SCENERY_KIND]
    spoken_sourced = [
        p
        for p in plates
        if p.get("source_unit_n") is not None
        and 1 <= int(p["source_unit_n"]) <= len(units)
        and units[int(p["source_unit_n"]) - 1].get("bucket") != "description"
    ]

    # A plate whose source is spoken but which claims no legitimacy class is the
    # old illegal-harvest defect (R-P10), not a scenery plate.
    for p in spoken_sourced:
        kind = p.get("inventory_kind") or ""
        if kind in (SCENERY_KIND, "supplemental_spectacle"):
            continue
        n = int(p["source_unit_n"])
        errors.append(
            f"{p['id']}: source S{n} is spoken "
            f"({units[n - 1].get('bucket')}) with no legitimacy class — mark it "
            f"`narration_scenery` with its judged evidence, or "
            f"`supplemental_spectacle` for a concrete D10 event, or purge it "
            f"(R-P10)"
        )

    sheets: Counter[str] = Counter()
    for p in scenery:
        pid = p["id"]
        n = p.get("source_unit_n")
        if not isinstance(n, int) or not (1 <= n <= len(units)):
            errors.append(f"{pid}: source_unit_n {n!r} is not a unit in this chapter")
            continue
        unit = units[n - 1]
        if unit.get("bucket") == "description":
            errors.append(
                f"{pid}: S{n} is a description unit — that is the ordinary R-P1 "
                f"harvest; drop the narration_scenery marking"
            )
        phrase = normalize(p.get("stages_phrase") or "")
        if not phrase_is_literal(unit.get("text") or "", phrase):
            errors.append(
                f"{pid}: stages_phrase is not quoted from S{n} (R-P3) — "
                f"{phrase[:60]!r} is not in the spoken sentence, so nothing ties "
                f"this picture to the words or tells the cut when to land it"
            )
        elif len(phrase.split()) < MIN_PHRASE_WORDS:
            errors.append(
                f"{pid}: staged phrase {phrase!r} is under {MIN_PHRASE_WORDS} "
                f"words — too thin to compose from"
            )
        sheet = str(p.get("harvest_sheet") or "")
        if not sheet:
            errors.append(
                f"{pid}: no `harvest_sheet` — scenery harvest must name the "
                f"committed judged sheet it came from, otherwise there is no "
                f"evidence it was judged rather than swept up"
            )
        elif not (ROOT / sheet).is_file():
            errors.append(f"{pid}: harvest_sheet {sheet} does not exist")
        else:
            sheets[sheet] += 1
        answers = p.get("stageability") or {}
        missing = [t for t in TESTS if not str(answers.get(t) or "").strip()]
        if missing:
            errors.append(
                f"{pid}: stageability answer(s) {', '.join(missing)} missing — "
                f"the three tests ARE the judgment; a plate cannot inherit them"
            )
        if not str(p.get("harvest_why") or "").strip():
            warns.append(
                f"WARN {pid}: no `harvest_why` — record what the picture does for "
                f"this line while the judgment is fresh (D6)"
            )
        hits = watchlist_hits(phrase)
        if hits and not str(p.get("figurative_defense") or "").strip():
            errors.append(
                f"{pid}: S{n} staged phrase reads as {', '.join(hits)} and has no "
                f"`figurative_defense` — figurative VO holds place, it does not "
                f"author a picture (D17 / audit class 28)"
            )
        scene = str(p.get("scene") or "")
        if not scene:
            errors.append(f"{pid}: no `scene` — every image belongs to a locked scene (R-P8)")
        elif locks and scene not in locks:
            errors.append(
                f"{pid}: scene {scene!r} has no lock card — a place named in "
                f"narration still needs its card before its first image (R-P8)"
            )

    # Whether the pass was RUN is checkable; how much it should have yielded is
    # not. A quota would just be stamped, so the gate reports the share and warns
    # only about a pass that never happened.
    m = re.search(r"ch(\d+)", plates_path.name)
    # movie/ sits under the work root (the repo, for Accelerando). Sheets
    # live beside that work's data/, not always at the repo root.
    work_root = plates_path.parent.parent
    sheet_dir = (
        work_root / "data" / f"scenery_batches_ch{int(m.group(1)):02d}" / "_judge_sheets"
        if m
        else None
    )
    emitted = sorted(sheet_dir.glob("batch_*.txt")) if sheet_dir and sheet_dir.is_dir() else []
    if not emitted:
        warns.append(
            f"WARN no scenery judge sheets for this chapter — the narration "
            f"harvest pass (R-P5) has not been run, so inventory can only be "
            f"description leftovers (audit class 13): "
            f"build_plates.py --chapter N --emit-scenery-sheets"
        )
    elif not scenery:
        warns.append(
            f"WARN {len(emitted)} scenery judge sheet(s) emitted but no "
            f"narration_scenery plate was ingested — either the judgment pass is "
            f"unfinished, or this chapter genuinely narrates nothing "
            f"photographable, which is rare enough to say out loud"
        )

    spoken_units = sum(
        1 for u in units if u.get("bucket") in ("narration", "dialog")
    )
    desc_plates = len(plates) - len(scenery)
    share = (len(scenery) / len(plates)) if plates else 0.0
    print(
        f"scenery harvest: plates={len(plates)} "
        f"(description-sourced={desc_plates}, narration_scenery={len(scenery)}, "
        f"{share:.0%} of inventory) spoken_units={spoken_units} "
        f"sheets={len(sheets)}"
    )
    for n, _text in uncovered_narration(units, plates):
        warns.append(
            f"WARN uncovered narration S{n}: no plate quotes this line — "
            f"picture-only if it only paints the scene (class 8), or a plate "
            f"on these words if it stays narration (class 13)"
        )
    return errors, warns


def uncovered_narration(
    units: list[dict], plates: list[dict]
) -> list[tuple[int, str]]:
    """Narration lines no plate quotes. A worksheet, not a quota.

    A quota would be stamped. The director decides whether an uncovered line
    is picture-only or still spoken; the audit answers the list.
    """
    phrases = [
        re.sub(r"\s+", " ", str(p.get("stages_phrase") or "").strip())
        for p in plates
    ]
    phrases = [p for p in phrases if p]
    uncovered: list[tuple[int, str]] = []
    for n, unit in enumerate(units, 1):
        if unit.get("bucket") != "narration":
            continue
        text = re.sub(r"\s+", " ", str(unit.get("text") or "").strip())
        if any(phrase in text for phrase in phrases):
            continue
        uncovered.append((n, text))
    return uncovered


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--plates", type=Path)
    ap.add_argument("--buckets", type=Path)
    ap.add_argument("--locks", type=Path)
    ap.add_argument("--master", type=Path)
    args = ap.parse_args()

    plates_path, buckets_path = args.plates, args.buckets
    if args.master:
        master = args.master if args.master.is_absolute() else ROOT / args.master
        if not master.is_file():
            print(f"FAIL: master not found: {master}", file=sys.stderr)
            return 1
        from_master = resolve_from_master(master)
        plates_path = plates_path or from_master[0]
        buckets_path = buckets_path or from_master[1]

    if not plates_path:
        print("FAIL: pass --plates or --master", file=sys.stderr)
        return 2
    plates_path = plates_path if plates_path.is_absolute() else ROOT / plates_path
    if not buckets_path:
        m = re.search(r"ch(\d+)", plates_path.name)
        if m:
            buckets_path = ROOT / "movie" / f"ch{int(m.group(1)):02d}_buckets_v1.yaml"
    if not buckets_path:
        print("FAIL: pass --buckets (live bucket labels decide harvest legality)", file=sys.stderr)
        return 2
    buckets_path = buckets_path if buckets_path.is_absolute() else ROOT / buckets_path
    for p in (plates_path, buckets_path):
        if not p.is_file():
            print(f"FAIL: not found: {p}", file=sys.stderr)
            return 1

    locks_path = args.locks
    if locks_path is None:
        stem = plates_path.name.split("_plates")[0]
        locks_path = plates_path.parent / f"{stem}_scene_locks.yaml"
    locks_path = locks_path if locks_path.is_absolute() else ROOT / locks_path

    errors, warns = check(plates_path, buckets_path, locks_path)
    for w in warns:
        print(w)
    if errors:
        print(f"FAIL scenery harvest ({len(errors)}):")
        for e in errors:
            print(f"  - {e}")
        return 1
    print(f"PASS scenery harvest ({plates_path.name})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
