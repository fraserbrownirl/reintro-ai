#!/usr/bin/env python3
"""Work-rooted, on-stage character reference resolution.

Character canonicals live under `<work_root>/refs/<name>/` — never in a
hardcoded book-specific table. Both plate authoring (`build_plates.py`) and
provenance gating (`validate_plate_provenance.py`) import this module so
resolution and checking cannot drift apart.

On-stage discipline (class 6 / P2):
  - Explicit names in the staged phrase or derivation subject attach their
    canonicals.
  - Pronouns (`he`, `she`, `they`, …) resolve to characters already on stage
    (carried from earlier beats or the anchor), never to a cast member who
    arrives on a later sentence.
  - A place/walk continuation keeps the active walker when the plate is not
    unpeopled (`empty` / environment-only).
  - Unpeopled plates get no character references.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]

IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")
PRONOUN_RX = re.compile(r"\b(he|him|his|she|her|hers|they|them|their|theirs)\b", re.I)
ARRIVAL_VERB_RX = re.compile(
    r"\b(walked in|walks in|entered|enters|came in|comes in|"
    r"arrived|arrives|stepped in|met|meets|joined|joins|came up behind)\b",
    re.I,
)
UNPEOPLED_FRAMING_RX = re.compile(r"\b(environment|unpeopled|empty|no people)\b", re.I)


def work_root_for(path: Path, repo: Path = ROOT) -> Path:
    """Resolve the work root owning `path` (`works/<id>` or `repo` itself)."""
    resolved = path.resolve()
    repo_res = repo.resolve()
    cur = resolved if resolved.is_dir() else resolved.parent
    while True:
        if (cur / "work.yaml").is_file():
            return cur
        if cur == repo_res or cur.parent == cur:
            return repo_res
        cur = cur.parent


def _rel_str(path: Path, repo: Path) -> str:
    try:
        return path.resolve().relative_to(repo.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def canonical_files_in_dir(ref_dir: Path) -> list[Path]:
    """Return canonical reference image(s) inside `<work>/refs/<name>/`."""
    if not ref_dir.is_dir():
        return []
    for stem in ("canonical",):
        for ext in IMAGE_SUFFIXES:
            cand = ref_dir / f"{stem}{ext}"
            if cand.is_file():
                return [cand]
    masters = sorted(
        p
        for p in ref_dir.iterdir()
        if p.is_file()
        and p.suffix.lower() in IMAGE_SUFFIXES
        and p.stem.startswith("master")
    )
    if masters:
        return masters[:2]
    images = sorted(
        p for p in ref_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES
    )
    return images[:2]


def discover_work_refs(work_root: Path, repo: Path = ROOT) -> dict[str, list[str]]:
    """Discover `{character_name: [repo_rel_ref_paths]}` under `<work_root>/refs/`."""
    refs_dir = work_root / "refs"
    if not refs_dir.is_dir():
        return {}
    found: dict[str, list[str]] = {}
    for child in sorted(refs_dir.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        files = canonical_files_in_dir(child)
        if files:
            found[child.name.lower()] = [_rel_str(p, repo) for p in files]
    return found


def discover_bible_names(work_root: Path) -> set[str]:
    """Character names declared by `<work_root>/data/characters/*_bible.yaml`."""
    chars_dir = work_root / "data" / "characters"
    if not chars_dir.is_dir():
        return set()
    names: set[str] = set()
    for path in chars_dir.glob("*_bible.yaml"):
        stem = path.stem
        if stem.endswith("_bible"):
            names.add(stem[: -len("_bible")].lower())
    return names


def character_visual_tag(name: str, work_root: Path) -> str:
    """Short positive wardrobe/silhouette cue from `<work>/data/characters/<name>_bible.yaml`.

    Keeps dim or rear-view shots anchored on the character's garment (e.g.
    Gladias's dark purple privacy robe) without pasting governance disclaimers.
    """
    key = name.strip().lower().replace(" ", "_")
    bible_path = work_root / "data" / "characters" / f"{key}_bible.yaml"
    if not bible_path.is_file():
        return ""
    try:
        doc = yaml.safe_load(bible_path.read_text()) or {}
    except (yaml.YAMLError, OSError):
        return ""
    inv = doc.get("invented_locked") or {}
    raw = str(inv.get("signature_silhouette") or "").strip()
    if not raw:
        return ""
    # Drop leading "Invented." marker and take only the first positive sentence.
    raw = re.sub(r"^\s*invented\.?\s*", "", raw, flags=re.I)
    first = re.split(r"(?<=[.!?])\s+", " ".join(raw.split()), maxsplit=1)[0].strip()
    # Drop negative clauses like "no logo, no privacy robe — the text never..."
    first = re.split(r"\s+[—–-]{1,2}\s+|\bno\s+(?:logo|privacy|street)\b", first, maxsplit=1, flags=re.I)[0]
    first = first.strip(" ,.;:")
    words = first.split()
    if len(words) > 16:
        first = " ".join(words[:16]).rstrip(",;:")
    return first


def character_visual_tags(names: list[str], work_root: Path) -> dict[str, str]:
    tags: dict[str, str] = {}
    for name in names:
        tag = character_visual_tag(name, work_root)
        if tag:
            tags[name.lower()] = tag
    return tags


def known_character_names(work_root: Path, repo: Path = ROOT) -> set[str]:
    """Every character name known to this work (refs + bibles)."""
    return set(discover_work_refs(work_root, repo)) | discover_bible_names(work_root)


def canonical_ref_paths(
    name: str, work_root: Path, repo: Path = ROOT
) -> list[str]:
    """Repo-relative canonical ref path(s) for `name` under `work_root/refs/`."""
    key = name.strip().lower().replace(" ", "_")
    refs = discover_work_refs(work_root, repo)
    return list(refs.get(key) or [])


def canonical_ref_path(name: str, root: Path = ROOT, repo: Path | None = None) -> str | None:
    """First canonical ref path for `name` under `root/refs/`."""
    paths = canonical_ref_paths(name, root, repo or ROOT)
    return paths[0] if paths else None


def ref_paths_for_names(
    names: list[str], work_root: Path = ROOT, repo: Path = ROOT, limit: int = 3
) -> list[str]:
    out: list[str] = []
    for name in names:
        for path in canonical_ref_paths(name, work_root, repo):
            if path not in out:
                out.append(path)
                if len(out) >= limit:
                    return out
    return out


def char_name_from_ref_path(ref_path: str) -> str | None:
    """Extract `<name>` from `.../refs/<name>/<file>` or `refs/<name>/<file>`."""
    norm = str(ref_path).replace("\\", "/")
    m = re.search(r"(?:^|/)refs/([^/]+)/[^/]+$", norm)
    return m.group(1).lower() if m else None


def ref_char_names(reference_images: list[str] | None) -> list[str]:
    """Character names already attached via `reference_images`."""
    names: list[str] = []
    for ref in reference_images or []:
        name = char_name_from_ref_path(str(ref))
        if name and name not in names:
            names.append(name)
    return names


def _name_pattern(name: str) -> str:
    tok = re.escape(name.lower()).replace("_", r"[- ]")
    return rf"\b{tok}\b|\b{tok}'s\b"


def named_chars_in_text(text: str, candidates: set[str] | list[str]) -> list[str]:
    """Return candidate character names explicitly mentioned in `text`."""
    lower = (text or "").lower()
    if not lower:
        return []
    found: list[str] = []
    for name in sorted(set(c.lower() for c in candidates if c)):
        if re.search(_name_pattern(name), lower):
            found.append(name)
    return found


def plate_text_blob(plate: dict) -> str:
    return " ".join(
        [
            str(plate.get("stages_phrase") or ""),
            str(plate.get("subject") or ""),
            str(plate.get("description_text") or ""),
        ]
    ).lower()


def is_unpeopled_plate(plate: dict | None = None, *, operator: str = "", framing: str = "") -> bool:
    if (operator or "").strip().lower() == "empty":
        return True
    fr = framing or (str((plate or {}).get("framing") or ""))
    if UNPEOPLED_FRAMING_RX.search(fr):
        return True
    return False


def _cast_entry_unit(
    name: str,
    lock: dict | None,
    units: list[dict] | None,
) -> int | None:
    """First unit inside the lock's unit range that mentions `name`, if known."""
    if not lock or not units:
        return None
    u_range = lock.get("units")
    if not (isinstance(u_range, list) and len(u_range) == 2):
        return None
    lo, hi = int(u_range[0]), int(u_range[1])
    pat = _name_pattern(name)
    for n in range(max(1, lo), min(len(units), hi) + 1):
        txt = str(units[n - 1].get("text") or "").lower()
        if re.search(pat, txt):
            return n
    return None


def _is_late_arrival(
    name: str,
    unit_n: int | None,
    lock: dict | None,
    units: list[dict] | None,
) -> bool:
    """True if `name` is in the lock cast only from a unit strictly after `unit_n`."""
    if unit_n is None or not lock:
        return False
    first_n = _cast_entry_unit(name, lock, units)
    if first_n is not None:
        return first_n > unit_n
    # Fallback when chapter units are unavailable: check whether the lock's
    # layout/place explicitly describes this character arriving/joining later.
    blob = f"{lock.get('place') or ''} {lock.get('layout') or ''}"
    for sent in re.split(r"(?<=[.!?])\s+", blob):
        if re.search(_name_pattern(name), sent.lower()) and ARRIVAL_VERB_RX.search(sent):
            # If the lock's opening unit is unit_n and this character is described
            # as meeting/joining/arriving, do not put them on the opening beat
            # unless the staged phrase itself names them.
            u_range = lock.get("units")
            if isinstance(u_range, list) and len(u_range) == 2 and unit_n == int(u_range[0]):
                return True
    return False


def on_stage_characters(
    text: str,
    *,
    work_root: Path,
    repo: Path = ROOT,
    lock: dict | None = None,
    unit_n: int | None = None,
    units: list[dict] | None = None,
    prior_stage: list[str] | None = None,
    default_walker: str | None = None,
    unpeopled: bool = False,
    keep_walker: bool = False,
) -> list[str]:
    """Determine which characters are actually on stage for this beat.

    Order of precedence:
      1. Unpeopled framing/operator -> [].
      2. Explicitly named characters in `text` -> always on stage.
      3. Pronouns in `text` -> resolve to characters already on stage
         (`prior_stage`, else lock cast members not gated as late arrivals,
         else `default_walker`).
      4. Walk / place beat with `keep_walker=True` -> keep active walker
         already on stage (never pulling in a future arrival).
    """
    if unpeopled:
        return []

    work_refs = discover_work_refs(work_root, repo)
    lock_cast = [
        str(c).strip().lower()
        for c in ((lock or {}).get("cast") or [])
        if str(c).strip()
    ]
    candidates = set(work_refs) | set(lock_cast) | discover_bible_names(work_root)

    explicit = named_chars_in_text(text, candidates)
    if explicit:
        return explicit

    prior = [c.lower() for c in (prior_stage or []) if c]
    eligible_lock = [
        c for c in lock_cast if not _is_late_arrival(c, unit_n, lock, units)
    ]

    if PRONOUN_RX.search(text or ""):
        if prior:
            return prior
        if eligible_lock:
            return eligible_lock
        if default_walker:
            return [default_walker.lower()]
        return []

    if keep_walker:
        if prior:
            return prior
        if len(eligible_lock) == 1:
            return eligible_lock
        if default_walker and (not lock_cast or default_walker.lower() in eligible_lock):
            return [default_walker.lower()]
    return []


def resolve_refs_for_beat(
    text: str,
    *,
    work_root: Path,
    repo: Path = ROOT,
    lock: dict | None = None,
    unit_n: int | None = None,
    units: list[dict] | None = None,
    prior_stage: list[str] | None = None,
    default_walker: str | None = None,
    unpeopled: bool = False,
    keep_walker: bool = False,
) -> tuple[list[str], list[str]]:
    """Return `(ref_paths, on_stage_names)` for a staged beat."""
    names = on_stage_characters(
        text,
        work_root=work_root,
        repo=repo,
        lock=lock,
        unit_n=unit_n,
        units=units,
        prior_stage=prior_stage,
        default_walker=default_walker,
        unpeopled=unpeopled,
        keep_walker=keep_walker,
    )
    return ref_paths_for_names(names, work_root, repo), names


def char_refs_for_derivation(
    anchor: dict,
    lock: dict | None,
    *,
    root: Path = ROOT,
    repo: Path | None = None,
    operator: str = "",
    subject: str = "",
    unit_n: int | None = None,
    units: list[dict] | None = None,
) -> list[str]:
    """Character ref paths a derivation should carry.

    Uses `root` as the work root (`works/<id>` or repo root) and `repo` as the
    repository root for relative paths. Preserves the anchor's on-stage
    character refs plus any character explicitly named in `subject`; never
    blindly copies future arrivals from `lock.cast`, and returns `[]` for
    `empty` (unpeopled) derivations.
    """
    if is_unpeopled_plate(operator=operator):
        return []

    repo_root = repo or ROOT
    work_refs = discover_work_refs(root, repo_root)
    lock_cast = [
        str(c).strip().lower()
        for c in ((lock or {}).get("cast") or [])
        if str(c).strip()
    ]
    candidates = set(work_refs) | set(lock_cast) | discover_bible_names(root)

    names: list[str] = []
    # 1. Preserve characters already attached to the anchor.
    for name in ref_char_names(anchor.get("reference_images")):
        if name not in names:
            names.append(name)

    # 2. Add any character explicitly named in the derivation's subject or
    #    anchor's staged phrase.
    for name in named_chars_in_text(
        f"{subject or ''} {anchor.get('stages_phrase') or ''}", candidates
    ):
        if name not in names:
            names.append(name)

    # 3. If still empty and the subject/phrase uses a pronoun, resolve only to
    #    eligible (non-late-arrival) lock cast members.
    if not names:
        eff_n = unit_n if unit_n is not None else anchor.get("source_unit_n")
        if eff_n is not None:
            eff_n = int(eff_n)
        inferred = on_stage_characters(
            f"{subject or ''} {anchor.get('stages_phrase') or ''}",
            work_root=root,
            repo=repo_root,
            lock=lock,
            unit_n=eff_n,
            units=units,
            keep_walker=False,
        )
        for name in inferred:
            if name not in names:
                names.append(name)

    return ref_paths_for_names(names, root, repo_root)


def merge_reference_images(
    plate: dict,
    lock: dict | None,
    *,
    root: Path = ROOT,
    repo: Path | None = None,
    anchor: dict | None = None,
    units: list[dict] | None = None,
) -> list[str]:
    """Return `reference_images` with required on-stage character refs appended."""
    repo_root = repo or ROOT
    existing = [str(r) for r in (plate.get("reference_images") or [])]
    if is_unpeopled_plate(plate, operator=str(plate.get("derivation") or "")):
        return existing

    non_refs = [r for r in existing if char_name_from_ref_path(r) is None]
    ref_paths = [r for r in existing if char_name_from_ref_path(r) is not None]

    work_refs = discover_work_refs(root, repo_root)
    lock_cast = [
        str(c).strip().lower()
        for c in ((lock or {}).get("cast") or [])
        if str(c).strip()
    ]
    candidates = set(work_refs) | set(lock_cast) | discover_bible_names(root)

    required_names: list[str] = []
    if anchor is not None:
        for name in ref_char_names(anchor.get("reference_images")):
            if name not in required_names:
                required_names.append(name)

    for name in named_chars_in_text(plate_text_blob(plate), candidates):
        if name not in required_names:
            required_names.append(name)

    if not required_names and PRONOUN_RX.search(plate_text_blob(plate)):
        eff_n = plate.get("source_unit_n")
        for name in on_stage_characters(
            plate_text_blob(plate),
            work_root=root,
            repo=repo_root,
            lock=lock,
            unit_n=int(eff_n) if eff_n is not None else None,
            units=units,
        ):
            if name not in required_names:
                required_names.append(name)

    for path in ref_paths_for_names(required_names, root, repo_root):
        if path not in ref_paths:
            ref_paths.append(path)

    return [*non_refs, *ref_paths]


def sync_plates_file(
    plates_path: Path,
    locks_path: Path | None = None,
    *,
    root: Path | None = None,
    repo: Path = ROOT,
    write: bool = False,
) -> tuple[int, list[str]]:
    """Patch `reference_images` on every plate; return `(changed_count, ids)`."""
    work_root = root or work_root_for(plates_path, repo)
    pkg = yaml.safe_load(plates_path.read_text())
    locks_by_id: dict[str, dict] = {}
    if locks_path and locks_path.is_file():
        locks_by_id = {
            s["id"]: s
            for s in (yaml.safe_load(locks_path.read_text()).get("scenes") or [])
        }

    plates = pkg.get("plates") or []
    by_id = {p["id"]: p for p in plates if p.get("id")}
    changed: list[str] = []
    for plate in plates:
        lock = locks_by_id.get(str(plate.get("scene") or ""))
        anchor = by_id.get(plate.get("derived_from")) if plate.get("derived_from") else None
        merged = merge_reference_images(
            plate, lock, root=work_root, repo=repo, anchor=anchor
        )
        before = [str(r) for r in (plate.get("reference_images") or [])]
        if merged != before:
            plate["reference_images"] = merged
            changed.append(str(plate["id"]))

    if write and changed:
        plates_path.write_text(
            yaml.safe_dump(pkg, sort_keys=False, allow_unicode=True)
        )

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
