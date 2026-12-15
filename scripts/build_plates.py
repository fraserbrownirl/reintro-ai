#!/usr/bin/env python3
"""General append-only description plate inventory (any chapter).

One `plate_S{n}_1` per stageable description unit. Composition classes rotate
(wide / medium / close / ots / environment) so harvest cannot recreate medium
monoculture.

Never rewrite framing/prompt on an existing plate id (relabel Goodharts variety).

Usage:
  python3 scripts/build_plates.py --chapter 3
  python3 scripts/build_plates.py --buckets movie/ch03_buckets_v1.yaml --out movie/ch03_plates.yaml
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import yaml

from derivation import (
    OPERATORS,
    POSITIVE_FRAMING_CUE,
    prompt_for,
    reference_grounding,
    scenery_prompt,
)
from plate_character_refs import (
    char_refs_for_derivation,
    character_visual_tags,
    discover_work_refs,
    is_unpeopled_plate,
    known_character_names,
    ref_char_names,
    resolve_refs_for_beat,
    work_root_for,
)
from framing import CANVAS_AR, SAFE_AREA_BRIEF
from scenery import (
    SCENERY_KIND,
    normalize,
    record_defects,
    sheet_text,
)

ROOT = Path(__file__).resolve().parents[1]

from workroot import ACCELERANDO, add_work_argument, resolve_work  # noqa: E402

COMPOSITION_CYCLE = [
    (
        "Wide establishing shot, grounded location light",
        "subjects small in a true wide / establishing frame; environment dominates",
    ),
    (
        "Medium mid-shot waist-up, grounded location light",
        "waist-up medium mid-shot; candid eyelines within the scene",
    ),
    (
        "Close-up insert, tight detail, grounded location light",
        "tight close-up or insert detail; heads centered with generous headroom",
    ),
    (
        "Over-the-shoulder shot from behind, grounded location light",
        "over-the-shoulder framing with foreground shoulder and midground subject centered",
    ),
    (
        "Environment only, unpeopled place, grounded location light",
        "unpeopled environment frame showing the place alone",
    ),
]


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def pick_phrase(text: str) -> str:
    t = norm(text)
    if len(t) <= 90:
        return t
    for m in re.finditer(
        r"\b[^.!?]{10,90}(?:stands?|walks?|sits?|enters?|turns?|holds?|wears?|hangs?)[^.!?]{0,40}",
        t,
        re.I,
    ):
        phrase = m.group(0).strip(" ,;:")
        if phrase in t:
            return phrase
    words = t.split()
    for n in range(min(14, len(words)), 5, -1):
        cand = " ".join(words[:n])
        if cand in t:
            return cand
    return t[:80]


def pick_refs(
    text: str,
    *,
    default_identity: str | None = None,
    fallback: bool = True,
    work_root: Path = ROOT,
    repo: Path = ROOT,
    lock: dict | None = None,
    unit_n: int | None = None,
    units: list[dict] | None = None,
    prior_stage: list[str] | None = None,
    unpeopled: bool = False,
    keep_walker: bool = False,
) -> list[str]:
    """Work-rooted, on-stage character reference resolution."""
    refs, _names = resolve_refs_for_beat(
        text,
        work_root=work_root,
        repo=repo,
        lock=lock,
        unit_n=unit_n,
        units=units,
        prior_stage=prior_stage,
        default_walker=default_identity if fallback else None,
        unpeopled=unpeopled,
        keep_walker=keep_walker or fallback,
    )
    return refs


def is_excluded(u: dict) -> str | None:
    t = u["text"].strip()
    if t == "* * *":
        return "scene break '* * *' — structural separator, never a still"
    if re.fullmatch(r"[\W_]+", t):
        return "punctuation residue — not a picture"
    # The quote splitter leaves the tag behind: ", he asked." / ", the boy shouted."
    if t.startswith(",") and len(t.split()) <= 10 and re.search(
        r"\b(said|says|asked|asks|replied|replies|shouted|shouts|"
        r"answered|answers|yelled|yells|reminding)\b",
        t,
        re.I,
    ):
        return "dialog-attribution crumb — the quote was split off this tag"
    if re.fullmatch(r"(?i)sarcastically\s*:", t):
        return "dialog-attribution fragment — bare delivery adverb"
    if re.fullmatch(
        r"(he|she|it|they|Manfred|Annette|Pam|Pamela|Gianni|Aineko|Monica|Macx|"
        r"Amber|Pierre|Sadeq|Spring-Heeled Jack|Alan)\s+"
        r"(says?|asks?|replies?|mumbles?|mutters?|sighs?|whispers?|snaps?|"
        r"explains?|reads?|announces?|shouts?|grins?|glances?)\.?",
        t,
        re.I,
    ):
        return "dialog-attribution fragment — pure speech tag"
    if len(t.split()) <= 4 and re.search(
        r"\b(says?|asks?|replies?|mumbles?|mutters?|shouts?|announces?|"
        r"chirpily|placidly|sighs?)\b",
        t,
        re.I,
    ):
        return "dialog-attribution fragment — short speech tag"
    if len(t.split()) <= 6 and re.search(
        r"\b(glances? at|grins? at|looks? (?:up|down|around)|nods?)\b", t, re.I
    ):
        return "dialog-attribution / micro-gesture crumb — not a distinct plate"
    if re.search(r"\b(accent|sounds as |chirpily|voice sounds)\b", t, re.I) and len(
        t.split()
    ) <= 20:
        return "audio-only description (voice quality) — nothing to stage"
    return None


def description_framing(
    text: str, cycle_i: int, *, work_root: Path = ROOT
) -> tuple[str, str, int]:
    """Content-matched composition. A place with nobody in it is the place.

    The cycle is only for lines that name neither a person nor a place, so a
    photograph of a park is not rotated into a waist-up portrait.
    """
    tl = text.lower()
    known = sorted(known_character_names(work_root, ROOT))
    extra = "|".join(re.escape(k).replace("_", "[- ]") for k in known)
    person_pat = (
        r"\b(he|she|him|her|they|them|man|woman|men|women|"
        r"crowd|tourist|blond|victim|youth|humans?|couple|partner"
        + (f"|{extra}" if extra else "")
        + r")\b"
    )
    has_person = bool(re.search(person_pat, tl))
    if not has_person and re.search(
        r"\b(street|plaza|room|hall|airport|hotel|pub|bridge|statue|"
        r"park|gate|downtown|fountain)\b",
        tl,
    ):
        framing, size_brief = COMPOSITION_CYCLE[4]
        return framing, size_brief, cycle_i
    if re.search(r"\b(face|eyes?|glasses|hand|ring|plaque|detail)\b", tl):
        framing, size_brief = COMPOSITION_CYCLE[2]
        return framing, size_brief, cycle_i
    framing, size_brief = COMPOSITION_CYCLE[cycle_i % 4]
    return framing, size_brief, cycle_i + 1


def make_prompt(
    phrase: str,
    framing: str,
    full: str,
    size_brief: str,
    *,
    char_names: list[str] | None = None,
    char_tags: dict[str, str] | None = None,
) -> str:
    """Positive-only description prompt. Governance prose stays in gates."""
    parts = [f"{framing.rstrip('.')}. {size_brief.rstrip('.')}."]
    parts.append(f'Moment: "{phrase}".')
    ctx = norm(full)
    if ctx and ctx != norm(phrase):
        parts.append(f"Context: {ctx}")
    refs = reference_grounding(char_names, has_scene_ref=False, char_tags=char_tags)
    if refs:
        parts.append(refs)
    parts.append(POSITIVE_FRAMING_CUE)
    return " ".join(parts)


def literal_phrase(u: dict, phrase: str) -> str:
    if phrase in u["text"]:
        return phrase
    nt = u["text"]
    m = re.match(r"\s*(.{20,100}?)(?:\.|$)", nt)
    chunk = (m.group(1) if m else nt[:80]).strip()
    for L in range(len(chunk), 8, -1):
        if chunk[:L] in nt:
            return chunk[:L]
    return nt.strip()[:40]


def next_rank(by_id: dict[str, dict], n: int) -> int:
    rank = 2
    while f"plate_S{n}_{rank}" in by_id:
        rank += 1
    return rank


SHEET_BATCH = 80


def emit_scenery_sheets(
    units: list[dict], chapter: int, lo: int, hi: int, root: Path | None = None
) -> int:
    """Write judge sheets so spoken scenery is harvested by judgment, per line.

    Mechanical: it selects nothing and decides nothing. It lays out the spoken
    units in reading order for an agent to judge against the three stageability
    tests. The sheets are committed as provenance — the evidence that inventory
    came from reading the chapter rather than from a pattern match over it.
    """
    out_dir = (root or ROOT) / "data" / f"scenery_batches_ch{chapter:02d}"
    (out_dir / "_judge_sheets").mkdir(parents=True, exist_ok=True)
    spoken = [
        {"n": n, "bucket": u["bucket"], "text": u["text"]}
        for n, u in enumerate(units, 1)
        if lo <= n <= hi and u["bucket"] in ("narration", "dialog")
    ]
    batches = [
        spoken[i : i + SHEET_BATCH] for i in range(0, len(spoken), SHEET_BATCH)
    ] or [[]]
    for i, items in enumerate(batches):
        (out_dir / "_judge_sheets" / f"batch_{i}.txt").write_text(
            sheet_text(chapter, i, items)
        )
        (out_dir / f"batch_{i}.json").write_text(
            json.dumps({"chapter": chapter, "batch": i, "units": items}, indent=1)
        )
    print(
        f"wrote {len(batches)} scenery judge sheet(s) for {len(spoken)} spoken "
        f"unit(s) → {out_dir.relative_to(ROOT)}/_judge_sheets/"
    )
    print("next: an agent judges each sheet (most units harvest nothing), writes")
    print(f"  {out_dir.relative_to(ROOT)}/judged.yaml   # records: n / stages_phrase / scene / tests / why")
    print("then: build_plates.py --scenery <that file> --plates … --locks …")
    return 0


def scenery_mode(
    judged_path: Path,
    plates_path: Path,
    locks_path: Path,
    units: list[dict],
    chapter: int,
    default_identity: str | None,
    still_root: str | None = None,
    work_root: Path | None = None,
) -> int:
    """Turn judged narration-scenery records into plate records.

    The judgment is already made and written down; this writes ids, prompts and
    refs so they cannot drift, and refuses records that do not carry their
    evidence (literal phrase, three answered tests, a scene, a why).
    """
    eff_work_root = work_root or work_root_for(plates_path, ROOT)
    doc = yaml.safe_load(judged_path.read_text()) or {}
    records = doc.get("harvest") or doc.get("units") or []
    locks = {
        s["id"]: s
        for s in (yaml.safe_load(locks_path.read_text()).get("scenes") or [])
    }
    pkg = yaml.safe_load(plates_path.read_text()) if plates_path.exists() else {}
    plates: list[dict] = list(pkg.get("plates") or [])
    by_id = {p["id"]: p for p in plates}
    still_root = still_root or f"out/ch{chapter:02d}/stills"
    try:
        sheet_rel = str(judged_path.relative_to(ROOT))
    except ValueError:
        raise SystemExit(
            f"judged sheet {judged_path} is outside the repo — harvest judgment "
            f"is provenance and has to be committed with the chapter "
            f"(data/scenery_batches_ch{chapter:02d}/)"
        )

    problems: list[str] = []
    added: list[str] = []
    # Track who is on stage in reading order across beats so pronouns and
    # walk continuations keep the active walker without pulling in a later
    # arrival from `lock.cast` before their entrance unit.
    active_stage: list[str] = []
    by_class = {c[0]: c for c in COMPOSITION_CYCLE}

    for rec in records:
        defects = record_defects(rec, units)
        if defects:
            problems.extend(defects)
            continue
        n = int(rec["n"])
        scene = str(rec["scene"])
        if scene not in locks:
            problems.append(
                f"S{n}: scene {scene!r} has no lock card in {locks_path.name} — a "
                f"newly named place needs its own card before its first image (R-P8)"
            )
            continue
        unit = units[n - 1]
        phrase = normalize(rec["stages_phrase"])
        rank = 1 if f"plate_S{n}_1" not in by_id else next_rank(by_id, n)
        pid = f"plate_S{n}_{rank}"
        lock = locks[scene]
        declared_framing = str(rec.get("framing_class") or "")
        unpeopled = is_unpeopled_plate(framing=declared_framing)
        refs, on_stage = resolve_refs_for_beat(
            phrase,
            work_root=eff_work_root,
            repo=ROOT,
            lock=lock,
            unit_n=n,
            units=units,
            prior_stage=active_stage,
            default_walker=default_identity,
            unpeopled=unpeopled,
            keep_walker=False,
        )
        if on_stage:
            active_stage = list(on_stage)
        framing, size_brief = COMPOSITION_CYCLE[4 if not on_stage else 1]
        if declared_framing in by_class:
            framing, size_brief = by_class[declared_framing]
        char_names = ref_char_names(refs)
        char_tags = character_visual_tags(char_names, eff_work_root)
        entry = {
            "id": pid,
            "source_unit_n": n,
            "source_unit_id": unit["id"],
            "bucket": unit["bucket"],
            "inventory_kind": SCENERY_KIND,
            "harvest_sheet": sheet_rel,
            "stages_phrase": phrase,
            "description_text": normalize(unit["text"]),
            "scene": scene,
            "serves_spoken": n,
            "stageability": rec.get("tests"),
            "harvest_why": rec.get("why"),
            "framing": framing,
            "prompt": scenery_prompt(
                framing, size_brief, phrase, lock, char_names=char_names, char_tags=char_tags
            ),
            "reference_images": refs,
            "still_path": f"{still_root}/{pid}.png",
            "generator": "cursor_generate_image",
            "aspect_ratio": "16:9",
        }
        if rec.get("figurative_defense"):
            entry["figurative_defense"] = rec["figurative_defense"]
        plates.append(entry)
        by_id[pid] = entry
        added.append(f"{pid} (S{n} {unit['bucket']})")

    if problems:
        print(f"FAIL scenery harvest ({len(problems)}):")
        for p in problems:
            print(f"  - {p}")
        return 1

    pkg.setdefault("package_id", f"ch{chapter:02d}_plates")
    pkg["plates"] = plates
    pkg["plate_count"] = len(plates)
    pkg["prompt_source"] = "description_and_judged_narration_scenery"
    plates_path.write_text(
        yaml.safe_dump(pkg, sort_keys=False, allow_unicode=True, width=110)
    )
    print(f"wrote {len(added)} scenery plate record(s) to {plates_path.name}")
    print("next: GenerateImage per record (anchor first where the scene has one), then")
    print("  python3 scripts/validate_scenery_harvest.py --plates … --buckets …")
    return 0


def scene_root_still(plates: list[dict], scene: str) -> str | None:
    """The scene's first anchor still.

    A later moment is still that place. A derivation of the later moment must
    name this still in reference_images, or the queue will not serve it and
    the derivation gate will call it a fresh roll of the scene (R-P2).
    """
    anchors = [
        p
        for p in plates
        if p.get("anchor")
        and str(p.get("scene")) == scene
        and p.get("screen") is not True
        and (p.get("inventory_kind") or "")
        not in {"source_figure", "supplemental_spectacle"}
    ]
    if not anchors:
        return None
    root = min(anchors, key=lambda p: (int(p.get("source_unit_n") or 10**9), p["id"]))
    still = str(root.get("still_path") or "")
    return still or None


def derive_mode(
    plan_path: Path,
    plates_path: Path,
    locks_path: Path,
    *,
    work_root: Path | None = None,
    repo: Path = ROOT,
) -> int:
    """Write derivation records from an agent-authored derivation plan.

    Judgment stays in the plan (which operator serves which beat, and why);
    this only writes the records so ids, prompts, and the anchor reference
    cannot be authored inconsistently by hand. A derivation never restates the
    claim: it inherits its anchor's `stages_phrase`, because a second camera
    position is not a second assertion about the text.
    """
    eff_work_root = work_root or work_root_for(plates_path, repo)
    plan = yaml.safe_load(plan_path.read_text())
    locks = {
        s["id"]: s
        for s in (yaml.safe_load(locks_path.read_text()).get("scenes") or [])
    }
    pkg = yaml.safe_load(plates_path.read_text())
    plates: list[dict] = list(pkg.get("plates") or [])
    by_id = {p["id"]: p for p in plates}

    added: list[str] = []
    for scene in plan.get("scenes") or []:
        sid = scene["scene"]
        lock = locks.get(sid)
        if lock is None:
            raise SystemExit(
                f"scene {sid}: no lock card in {locks_path.name} — harvest the "
                f"place once before deriving images of it (R-P8)"
            )
        anchor_id = scene["anchor"]
        anchor = by_id.get(anchor_id)
        if anchor is None:
            raise SystemExit(
                f"scene {sid}: anchor {anchor_id} is not in {plates_path.name}"
            )
        # Read the place's first still before this moment is marked an anchor,
        # so a newly declared moment cannot become the root of its own scene.
        root_still = scene_root_still(plates, sid)
        anchor["anchor"] = True
        anchor["scene"] = sid
        if scene.get("anchor_reason"):
            anchor["anchor_reason"] = scene["anchor_reason"]
        n = int(anchor["source_unit_n"])
        base_refs = [str(anchor["still_path"])]
        if root_still and root_still not in base_refs:
            base_refs.append(root_still)
        for spec in scene.get("derivations") or []:
            op = spec["operator"]
            if op not in OPERATORS:
                raise SystemExit(
                    f"scene {sid}: unknown operator {op!r} — the vocabulary is "
                    f"{', '.join(sorted(OPERATORS))} (R-P2)"
                )
            subj = spec.get("subject") or ""
            char_refs = char_refs_for_derivation(
                anchor,
                lock,
                root=eff_work_root,
                repo=repo,
                operator=op,
                subject=subj,
                unit_n=n,
            )
            char_names = ref_char_names(char_refs)
            char_tags = character_visual_tags(char_names, eff_work_root)
            rank = next_rank(by_id, n)
            pid = f"plate_S{n}_{rank}"
            entry = {
                "id": pid,
                "source_unit_n": n,
                "source_unit_id": anchor["source_unit_id"],
                "bucket": anchor.get("bucket") or "description",
                "stages_phrase": anchor["stages_phrase"],
                "description_text": anchor.get("description_text"),
                "scene": sid,
                "derived_from": anchor_id,
                "derivation": op,
                "subject": spec.get("subject"),
                "serves_spoken": spec.get("beat"),
                "framing": OPERATORS[op]["size"],
                "prompt": prompt_for(
                    op,
                    lock,
                    anchor["stages_phrase"],
                    subj,
                    char_names=char_names,
                    char_tags=char_tags,
                ),
                "reference_images": [*base_refs, *char_refs],
                "still_path": f"{Path(anchor['still_path']).parent}/{pid}.png",
                "generator": "cursor_generate_image",
                "aspect_ratio": "16:9",
                "angle_rank": rank,
            }
            # A camera move of a spoken plate is still that spoken claim.
            for key in (
                "inventory_kind",
                "harvest_sheet",
                "stageability",
                "harvest_why",
                "figurative_defense",
            ):
                if anchor.get(key):
                    entry[key] = anchor[key]
            plates.append(entry)
            by_id[pid] = entry
            added.append(f"{pid} ({op} of {anchor_id})")
        print(
            f"scene {sid}: anchor {anchor_id} + "
            f"{len(scene.get('derivations') or [])} derivation(s)"
        )

    pkg["plates"] = plates
    pkg["plate_count"] = len(plates)
    plates_path.write_text(
        yaml.safe_dump(pkg, sort_keys=False, allow_unicode=True, width=110)
    )
    print(f"wrote {len(added)} derivation record(s) to {plates_path.name}")
    print("next: GenerateImage each with reference_image_paths as written, then")
    print("  python3 scripts/validate_plates.py --plates … --write")
    print(f"  python3 scripts/validate_plate_derivation.py --plates {plates_path.name}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--chapter", type=int, default=None)
    add_work_argument(ap)
    ap.add_argument("--buckets", type=Path, default=None)
    ap.add_argument("--from", dest="lo", type=int, default=1)
    ap.add_argument("--to", dest="hi", type=int, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument(
        "--derive",
        action="store_true",
        help="Write derivation records from --plan instead of harvesting _1 plates",
    )
    ap.add_argument("--plan", type=Path, default=None, help="Derivation plan YAML")
    ap.add_argument("--plates", type=Path, default=None, help="Plates package to extend")
    ap.add_argument("--locks", type=Path, default=None, help="Scene lock cards YAML")
    ap.add_argument(
        "--emit-scenery-sheets",
        action="store_true",
        help="Lay out spoken units as judge sheets for narration-scenery harvest",
    )
    ap.add_argument(
        "--scenery",
        type=Path,
        default=None,
        help="Judged narration-scenery records → plate records (needs --locks)",
    )
    ap.add_argument(
        "--default-identity",
        default=None,
        help="Fallback face when description names no cast member "
        "(ch01–02: manfred; Halo/ch04+: amber). Required for new chapters.",
    )
    args = ap.parse_args()
    work = resolve_work(args.work)
    art = work.root

    if args.derive:
        if not (args.plan and args.plates and args.locks):
            raise SystemExit("--derive needs --plan, --plates and --locks")
        return derive_mode(
            *(
                p if p.is_absolute() else art / p
                for p in (args.plan, args.plates, args.locks)
            ),
            work_root=art,
            repo=ROOT,
        )

    chapter = args.chapter
    if args.buckets:
        buckets_path = args.buckets if args.buckets.is_absolute() else art / args.buckets
    elif chapter:
        buckets_path = art / "movie" / f"ch{chapter:02d}_buckets_v1.yaml"
    else:
        raise SystemExit("need --chapter or --buckets")

    if chapter is None:
        m = re.search(r"ch(\d+)", buckets_path.name)
        chapter = int(m.group(1)) if m else 0

    CHAPTER_DEFAULT_IDENTITY = {1: "manfred", 2: "manfred", 3: "manfred", 4: "amber"}
    if work.id == ACCELERANDO:
        default_identity = args.default_identity or CHAPTER_DEFAULT_IDENTITY.get(chapter)
    else:
        # Another book's chapter 1 is not Manfred. The rail requires the flag.
        default_identity = args.default_identity
    if not default_identity:
        raise SystemExit(
            f"need --default-identity for chapter {chapter} "
            f"(e.g. amber for Halo chapters)"
        )
    known = known_character_names(art, ROOT)
    if known and default_identity.lower() not in known:
        raise SystemExit(
            f"unknown --default-identity {default_identity!r} "
            f"(known under {art.relative_to(ROOT) if art != ROOT else 'repo'}: "
            f"{', '.join(sorted(known))})"
        )

    units = yaml.safe_load(buckets_path.read_text())["units"]
    by_n = {i + 1: u for i, u in enumerate(units)}
    hi = args.hi or len(units)

    if args.emit_scenery_sheets:
        return emit_scenery_sheets(units, chapter, args.lo, hi, root=art)

    if args.scenery:
        if not args.locks:
            raise SystemExit("--scenery needs --locks (every image belongs to a scene)")
        judged = args.scenery if args.scenery.is_absolute() else art / args.scenery
        locks = args.locks if args.locks.is_absolute() else art / args.locks
        plates_path = args.plates or Path("movie") / f"ch{chapter:02d}_plates.yaml"
        plates_path = plates_path if plates_path.is_absolute() else art / plates_path
        return scenery_mode(
            judged,
            plates_path,
            locks,
            units,
            chapter,
            default_identity,
            still_root=work.still_root(chapter),
            work_root=art,
        )

    out = args.out
    if out is None:
        out = art / "movie" / f"ch{chapter:02d}_plates.yaml"
    elif not out.is_absolute():
        out = art / out

    existing: dict = {}
    if out.exists():
        existing = yaml.safe_load(out.read_text()) or {}
    plates: list[dict] = list(existing.get("plates") or [])
    by_id = {p["id"]: p for p in plates}

    stageable: list[int] = []
    excluded: list[dict] = []
    added = 0
    cycle_i = sum(1 for p in plates if str(p.get("id", "")).endswith("_1"))
    still_root = work.still_root(chapter)

    for n in range(args.lo, hi + 1):
        u = by_n[n]
        if u["bucket"] != "description":
            continue
        reason = is_excluded(u)
        if reason:
            excluded.append({"n": n, "id": u["id"], "reason": reason})
            continue
        stageable.append(n)
        pid = f"plate_S{n}_1"
        if pid in by_id:
            continue
        phrase = pick_phrase(u["text"])
        if phrase not in u["text"] and phrase not in norm(u["text"]):
            words = norm(u["text"]).split()
            phrase = " ".join(words[: min(10, len(words))])
            if phrase not in norm(u["text"]):
                nt = norm(u["text"])
                w = nt.split()
                phrase = " ".join(w[: min(8, len(w))])
        # Prefer content-matched composition; cycle only among fitting classes
        # so character beats are never stamped "environment only".
        framing, size_brief, cycle_i = description_framing(
            u["text"], cycle_i, work_root=art
        )
        unpeopled = is_unpeopled_plate(framing=framing)
        refs = pick_refs(
            u["text"],
            default_identity=default_identity,
            fallback=not unpeopled,
            work_root=art,
            repo=ROOT,
            unpeopled=unpeopled,
        )
        char_names = ref_char_names(refs)
        char_tags = character_visual_tags(char_names, art)
        still = f"{still_root}/{pid}.png"
        entry = {
            "id": pid,
            "source_unit_n": n,
            "source_unit_id": u["id"],
            "bucket": "description",
            "stages_phrase": literal_phrase(u, phrase),
            "description_text": norm(u["text"]),
            "framing": framing,
            "prompt": make_prompt(
                phrase, framing, u["text"], size_brief, char_names=char_names, char_tags=char_tags
            ),
            "reference_images": refs,
            "still_path": still,
            "reuse_of": None,
            "generator": "cursor_generate_image",
            "aspect_ratio": "16:9",
        }
        plates.append(entry)
        by_id[pid] = entry
        added += 1

    pkg = {
        "package_id": existing.get("package_id") or f"ch{chapter:02d}_plates_{args.lo}-{hi}",
        "unit_range": existing.get("unit_range") or [args.lo, hi],
        "prompt_source": (
            "description_and_judged_narration_scenery"
            if any(p.get("inventory_kind") == "narration_scenery" for p in plates)
            else "description_only"
        ),
        "derivation_rules": {
            "R-P1": "every stageable description unit gets >=1 shot",
            "R-P2": (
                "append-only: new _1 plates cycle composition classes; every "
                "further angle is DERIVED from the scene anchor (--derive: "
                "anchor still in reference_images, operator from the closed "
                "vocabulary, no new content) — never a fresh text roll of the "
                "same scene, never relabel stills"
            ),
            "R-P3": "stages_phrase must be a literal substring of the source unit",
            "R-P4": "only declared exclusions may lack coverage",
            "R-P5": "prompts carry the 16:9 safe-area brief",
        },
        "delivery_contract": {
            "canvas_ar": round(CANVAS_AR, 4),
            "gate": "scripts/validate_plates.py",
            "safe_area_brief": SAFE_AREA_BRIEF,
        },
        "character_ref_root": (
            "refs/"
            if work.root == ROOT
            else f"{work.root.relative_to(ROOT).as_posix()}/refs/"
        ),
        "generator": "cursor_generate_image",
        "notes": existing.get("notes")
        or (
            f"Append-only ch{chapter:02d} inventory via build_plates.py. "
            "Composition change requires regenerating the still."
        ),
        "stageable_units": stageable,
        "excluded_units": excluded,
        "plate_count": len(plates),
        "plates": plates,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml.safe_dump(pkg, sort_keys=False, allow_unicode=True, width=100))
    bad = [p for p in plates if p["stages_phrase"] not in by_n[p["source_unit_n"]]["text"]]
    print(
        f"wrote {out.relative_to(ROOT)} plates={len(plates)} added={added} "
        f"excluded={len(excluded)} bad_phrase={len(bad)}"
    )
    if bad[:5]:
        for p in bad[:5]:
            print(" BAD", p["id"], repr(p["stages_phrase"][:50]))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
