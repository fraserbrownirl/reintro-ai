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

from plate_character_refs import (
    discover_work_refs,
    is_unpeopled_plate,
    named_chars_in_text,
    ref_char_names,
    work_root_for as _resolve_work_root,
)

ROOT = Path(__file__).resolve().parents[1]
CHUNK = 1024 * 1024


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


def work_id_of(path: Path, repo: Path) -> str:
    """accelerando at the repo root; a workbook is works/<id>/."""
    try:
        rel = path.resolve().relative_to(repo.resolve())
    except ValueError:
        return "accelerando"
    if len(rel.parts) >= 2 and rel.parts[0] == "works":
        return rel.parts[1]
    return "accelerando"


def chapter_of_dir(stills_dir: Path) -> int | None:
    """`.../ch01/stills` → 1. The chapter number is the parent directory."""
    m = re.match(r"ch0*(\d+)", stills_dir.parent.name)
    return int(m.group(1)) if m else None


def iter_still_dirs(repo: Path) -> list[Path]:
    dirs = list(repo.glob("out/ch*/stills"))
    dirs.extend(repo.glob("works/*/out/ch*/stills"))
    return [d for d in dirs if d.is_dir()]


def foreign_byte_hits(still: Path, work_id: str, chapter: int, repo: Path) -> list[Path]:
    """Stills in another work, any plate id, including the same chapter number.

    Same work and same chapter is this package (a repeated image is D16, not
    class 27). Same work and a different chapter still matches on the filename,
    which is the original colliding-id check.
    """
    mine = sha256(still)
    hits: list[Path] = []
    for directory in iter_still_dirs(repo):
        wid = work_id_of(directory, repo)
        ch = chapter_of_dir(directory)
        same_package = wid == work_id and ch == chapter
        if same_package:
            continue
        names = directory.glob("*.png") if wid != work_id else directory.glob(still.name)
        for twin in names:
            try:
                if twin.resolve() == still.resolve():
                    continue
                if sha256(twin) == mine:
                    hits.append(twin)
                    return hits
            except OSError:
                continue
    return hits


def foreign_ref_errors(package: dict, plates_path: Path, repo: Path) -> list[str]:
    """A workbook must not borrow another script's character refs."""
    wid = work_id_of(plates_path, repo)
    if wid == "accelerando":
        return []
    raw = str(package.get("character_ref_root") or "").strip()
    if not raw:
        return []
    resolved = (repo / raw).resolve()
    own = (repo / "works" / wid / "refs").resolve()
    if resolved == own or own in resolved.parents:
        return []
    return [
        f"character_ref_root {raw!r} resolves to {resolved}, outside this "
        f"work's refs/ — another script's cast (class 27)"
    ]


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


def work_root_for(plates_path: Path, repo: Path = ROOT) -> Path:
    """`movie/` sits directly under the work root, repo root for Accelerando."""
    return _resolve_work_root(plates_path, repo)


def framing_beside(plates_path: Path) -> dict | None:
    """Framing measured for this plate package, when a gate has written it."""
    if not plates_path.stem.endswith("_plates"):
        return None
    cand = plates_path.with_name(plates_path.stem[: -len("_plates")] + "_framing.yaml")
    if not cand.is_file():
        return None
    return yaml.safe_load(cand.read_text()) or {}


def _is_character_reference(path: str, ref_root: str) -> bool:
    """A character reference lives under a refs directory.

    Naming the scene's own still in `reference_images` keeps the room. It does
    not keep a face: the next plate of that person is still a free roll.
    """
    norm = str(path).replace("\\", "/")
    if norm.startswith("refs/") or "/refs/" in f"/{norm}":
        return True
    root = ref_root.replace("\\", "/").strip("/")
    return bool(root) and (norm == root or norm.startswith(root + "/"))


def unreferenced_face_errors(
    plates: list[dict],
    framing: dict,
    only_ids: set[str] | None,
    ref_root: str = "",
) -> list[str]:
    """A measured face with no character reference is a new person every still.

    A staged face whose only reference is another still of the scene was
    free-rolled. The scene still is not a character reference.
    """
    by_id = {p.get("id"): p for p in plates}
    errors: list[str] = []
    for fr in framing.get("framings") or []:
        if not fr.get("staged_faces"):
            continue
        pid = fr.get("plate_id")
        if only_ids is not None and pid not in only_ids:
            continue
        plate = by_id.get(pid) or {}
        refs = [str(r) for r in (plate.get("reference_images") or [])]
        if any(_is_character_reference(r, ref_root) for r in refs):
            continue
        errors.append(
            f"{pid}: staged face with no character reference — "
            f"the still free-rolls a person (D15 / class 6)"
        )
    return errors


def check_plates(
    plates: list[dict],
    chapter: int,
    *,
    only_ids: set[str] | None = None,
    used_by: dict[str, list[str]] | None = None,
    artifact_root: Path | None = None,
    repo: Path | None = None,
    package: dict | None = None,
    plates_path: Path | None = None,
) -> tuple[list[str], list[str]]:
    """Return (errors, advisories)."""
    errors: list[str] = []
    advisories: list[str] = []
    repo = repo or ROOT
    legal_roots = chapter_stills_roots(chapter, artifact_root)
    legal_resolved = {r.resolve() for r in legal_roots if r.exists()}
    prefix = f"ch{chapter:02d}_"
    if package is not None and plates_path is not None:
        errors.extend(foreign_ref_errors(package, plates_path, repo))
        framing = framing_beside(plates_path)
        if framing:
            errors.extend(
                unreferenced_face_errors(
                    plates, framing, only_ids, str(package.get("character_ref_root") or "")
                )
            )

    by_id = {p.get("id"): p for p in plates if p.get("id")}
    eff_work_root = (
        artifact_root
        if artifact_root is not None
        else (work_root_for(plates_path, repo) if plates_path is not None else repo)
    )
    work_refs = discover_work_refs(eff_work_root, repo)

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

        still = repo / rel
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

        # Byte-identity with another work's still, any plate id. Same chapter
        # number is not the same package: a workbook's ch01 is not Accelerando's.
        wid = work_id_of(plates_path, repo) if plates_path is not None else "accelerando"
        hits = foreign_byte_hits(still, wid, chapter, repo)
        if hits:
            twin = hits[0]
            try:
                shown = twin.resolve().relative_to(repo.resolve())
            except ValueError:
                shown = twin
            errors.append(
                f"{pid}: still bytes identical to foreign-work "
                f"{shown} — ch{chapter:02d} tip is shipping another "
                f"script's picture{where}"
            )

        # Named character in phrase/text/subject must pull that work's canonical
        # refs — never a silent wrong-chapter default (ch04: Manfred on Amber)
        # and never a work-root miss (snowmoon1 ch03: Gladias dropped on S4_1).
        op = str(p.get("derivation") or "")
        if (p.get("inventory_kind") or "") != "source_figure" and not is_unpeopled_plate(
            p, operator=op
        ):
            refs = [str(r) for r in (p.get("reference_images") or [])]
            refs_joined = " ".join(refs).replace("\\", "/").lower()
            parent_id = p.get("derived_from")
            subj_text = str(p.get("subject") or "")
            if parent_id:
                # A derivation inherits its anchor's stages_phrase/description_text
                # (which may name two people in a two-shot). Who is on camera in
                # *this* angle is named by its subject (and explicit prompt refs).
                subject_chars = named_chars_in_text(subj_text, set(work_refs))
                prompt_chars = named_chars_in_text(
                    re.sub(r'Moment:\s*"[^"]*"', "", str(p.get("prompt") or "")),
                    set(work_refs),
                )
                required_chars = sorted(set(subject_chars) | set(prompt_chars))
            else:
                blob = " ".join(
                    [
                        str(p.get("stages_phrase") or ""),
                        subj_text,
                        str(p.get("description_text") or ""),
                        str(p.get("prompt") or ""),
                    ]
                )
                required_chars = named_chars_in_text(blob, set(work_refs))
            for name in required_chars:
                if f"refs/{name}/" not in refs_joined:
                    errors.append(
                        f"{pid}: stages/description names {name!r} but "
                        f"reference_images omit refs/{name}/ "
                        f"(have {refs or ['∅']}) — wrong-cast refs "
                        f"(D15 / audit class 6)"
                    )
            if parent_id and parent_id in by_id and op != "insert" and not required_chars:
                # Continuing shot of the anchor's cast with no narrower single-person
                # subject: must keep the parent anchor's character canonicals.
                parent_chars = ref_char_names(by_id[parent_id].get("reference_images"))
                for name in parent_chars:
                    if name in work_refs and f"refs/{name}/" not in refs_joined:
                        errors.append(
                            f"{pid}: derived from {parent_id} (carrying {name!r}) "
                            f"but reference_images omit refs/{name}/ "
                            f"(have {refs or ['∅']}) — derivation dropped "
                            f"character canonical (D15 / audit class 6)"
                        )

    return errors, advisories


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--master", type=Path, help="Tip master YAML (preferred)")
    ap.add_argument("--plates", type=Path, help="Plates package YAML")
    ap.add_argument("--chapter", type=int, help="Chapter number (required with --plates)")
    ap.add_argument(
        "--scan-root",
        type=Path,
        help="Repo root to scan for foreign stills. Defaults to this repo. "
        "Cases pass a fixture root so the check does not read the real library.",
    )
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

    scan_repo = (
        (args.scan_root if args.scan_root.is_absolute() else ROOT / args.scan_root)
        if args.scan_root
        else ROOT
    )
    errors, advisories = check_plates(
        plates,
        chapter,
        only_ids=only_ids,
        used_by=used_by,
        artifact_root=work_root_for(plates_path, scan_repo),
        repo=scan_repo,
        package=pkg,
        plates_path=plates_path,
    )
    for a in advisories:
        print(a)

    if errors:
        print(f"FAIL plate provenance ({len(errors)}):")
        for e in errors:
            print(f"  - {e}")
        kinds = []
        if any("staged face" in e for e in errors):
            kinds.append("a staged face with no character reference free-rolled a person")
        if any("foreign-work" in e or "still_path" in e or "source_unit_id" in e or "character_ref_root" in e for e in errors):
            kinds.append(
                "foreign-chapter or wrong-package still — regenerate under this chapter's stills"
            )
        if kinds:
            print("\n" + "; ".join(kinds) + ".")
        return 1

    print(f"PASS plate provenance (chapter {chapter})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
