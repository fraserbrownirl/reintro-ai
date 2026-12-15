#!/usr/bin/env python3
"""Render owed chapter stills via media_backend.generate_still.

Resumable, disk-authoritative runner (no lease protocol):
  - Skips any plate whose still_path is already a non-empty file on disk.
  - Refuses free-rolled derivations (reuses stills_queue._free_roll: a later
    plate of a locked scene must include the scene's first still in
    reference_images).
  - Renders in waves: anchors / ready plates first, then derivations whose
    anchor stills have landed on disk.
  - Writes each delivered still atomically via temp-file rename.
  - Fails loudly (non-zero) when FAL_KEY is missing, a free-roll plate is
    encountered, or blocked plates have missing dependencies.

Usage:
  python3 scripts/render_stills.py --chapter 3 --work snowmoon1
  python3 scripts/render_stills.py --chapter 3 --work snowmoon1 \\
      --plates-subset plate_S2_1,plate_S4_1,plate_S5_1
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import os
import sys
import threading
from pathlib import Path
from typing import Callable

import yaml

from media_backend import MissingApiKeyError, generate_still, require_fal_key
from stills_queue import _free_roll
from workroot import add_work_argument, resolve_work

ROOT = Path(__file__).resolve().parents[1]


def seed_for_plate(plate: dict, base_seed: int | None) -> int | None:
    """Explicit plate seed wins; otherwise derive a stable per-plate integer seed."""
    if plate.get("seed") is not None:
        return int(plate["seed"])
    if base_seed is None:
        return None
    digest = hashlib.sha256(f"{base_seed}:{plate['id']}".encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % (2**31 - 1)


def _resolve_path(rel_or_abs: str | Path, repo_root: Path) -> Path:
    p = Path(rel_or_abs)
    return p if p.is_absolute() else repo_root / p


def _delivered(plate: dict, repo_root: Path) -> bool:
    sp = _resolve_path(plate["still_path"], repo_root)
    return sp.is_file() and sp.stat().st_size > 0


def _missing_refs(plate: dict, repo_root: Path) -> list[str]:
    missing: list[str] = []
    for ref in plate.get("reference_images") or []:
        if str(ref).startswith(("http://", "https://", "data:")):
            continue
        if not _resolve_path(ref, repo_root).is_file():
            missing.append(str(ref))
    return missing


def _atomic_write(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(
        f".{target.name}.tmp.{os.getpid()}.{threading.get_ident()}"
    )
    try:
        with tmp.open("wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _parse_subset(raw: str | None) -> list[str] | None:
    if not raw:
        return None
    p = Path(raw)
    if p.is_file():
        ids = [
            line.strip()
            for line in p.read_text().splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
    else:
        ids = [item.strip() for item in raw.split(",") if item.strip()]
    return ids or None


def render_plates(
    plates_path: Path,
    *,
    repo_root: Path = ROOT,
    subset: list[str] | None = None,
    workers: int = 4,
    base_seed: int | None = 1,
    generator: Callable[..., bytes] = generate_still,
    check_key: bool = True,
) -> dict:
    """Render every owed plate in `plates_path` (or `subset`) in dependency waves."""
    pkg = yaml.safe_load(plates_path.read_text()) or {}
    all_plates: list[dict] = list(pkg.get("plates") or [])
    by_id = {p["id"]: p for p in all_plates if p.get("id")}

    if subset is not None:
        unknown = [pid for pid in subset if pid not in by_id]
        if unknown:
            raise ValueError(
                f"unknown plate id(s) in --plates-subset: {', '.join(unknown)}"
            )
        selected_ids = set(subset)
        targets = [p for p in all_plates if p.get("id") in selected_ids]
    else:
        targets = list(all_plates)

    # Published source figures are rendered by harvest_source_figures.py (P13).
    targets = [
        p
        for p in targets
        if (p.get("inventory_kind") or "") != "source_figure"
        and p.get("screen") is not True
    ]

    skipped: list[str] = []
    owed: list[dict] = []
    free_rolls: list[str] = []
    for plate in targets:
        if _delivered(plate, repo_root):
            skipped.append(plate["id"])
            continue
        if _free_roll(plate, all_plates):
            free_rolls.append(plate["id"])
            continue
        owed.append(plate)

    if free_rolls:
        raise RuntimeError(
            f"refusing {len(free_rolls)} free-roll plate(s) without scene root "
            f"anchor in reference_images: {', '.join(free_rolls[:8])}"
        )

    if check_key:
        require_fal_key()

    if not owed:
        return {"rendered": [], "skipped": skipped, "waves": 0}

    rendered: list[str] = []
    remaining = list(owed)
    waves = 0
    max_workers = max(1, int(workers))

    def _run_one(plate: dict) -> str:
        ref_paths = [
            ref
            if str(ref).startswith(("http://", "https://", "data:"))
            else _resolve_path(ref, repo_root)
            for ref in (plate.get("reference_images") or [])
        ]
        aspect = str(plate.get("aspect_ratio") or "16:9")
        seed = seed_for_plate(plate, base_seed)
        img_bytes = generator(
            str(plate["prompt"]),
            ref_paths,
            aspect_ratio=aspect,
            seed=seed,
        )
        if not img_bytes:
            raise RuntimeError(f"{plate['id']}: backend returned empty bytes")
        target = _resolve_path(plate["still_path"], repo_root)
        _atomic_write(target, img_bytes)
        return str(plate["id"])

    while remaining:
        ready = [p for p in remaining if not _missing_refs(p, repo_root)]
        blocked = [p for p in remaining if _missing_refs(p, repo_root)]
        if not ready:
            details = "; ".join(
                f"{p['id']} missing {', '.join(_missing_refs(p, repo_root))}"
                for p in blocked[:6]
            )
            raise RuntimeError(
                f"{len(blocked)} plate(s) blocked on missing reference image(s): "
                f"{details}"
            )
        waves += 1
        if max_workers == 1 or len(ready) == 1:
            for plate in ready:
                pid = _run_one(plate)
                rendered.append(pid)
                print(f"rendered {pid} → {plate['still_path']}")
        else:
            with concurrent.futures.ThreadPoolExecutor(
                max_workers=min(max_workers, len(ready))
            ) as pool:
                futs = {pool.submit(_run_one, p): p for p in ready}
                for fut in concurrent.futures.as_completed(futs):
                    plate = futs[fut]
                    pid = fut.result()
                    rendered.append(pid)
                    print(f"rendered {pid} → {plate['still_path']}")
        remaining = blocked

    return {"rendered": rendered, "skipped": skipped, "waves": waves}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--chapter", type=int, default=None, help="Chapter number")
    add_work_argument(ap)
    ap.add_argument(
        "--plates",
        type=Path,
        default=None,
        help="Explicit plates YAML (otherwise derived from --chapter and --work)",
    )
    ap.add_argument(
        "--plates-subset",
        default=None,
        help="Comma-separated plate ids or path to a newline-delimited list",
    )
    ap.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Concurrent fal requests per ready wave (default 4)",
    )
    ap.add_argument(
        "--seed",
        type=int,
        default=1,
        help="Base seed for deterministic per-plate seeding (default 1)",
    )
    args = ap.parse_args()

    work = resolve_work(args.work)
    if args.plates is not None:
        plates_path = args.plates if args.plates.is_absolute() else work.root / args.plates
    elif args.chapter is not None:
        plates_path = work.root / "movie" / f"ch{args.chapter:02d}_plates.yaml"
    else:
        print("FAIL: pass --chapter or --plates", file=sys.stderr)
        return 2

    if not plates_path.is_file():
        print(f"FAIL: plates file not found: {plates_path}", file=sys.stderr)
        return 1

    try:
        subset = _parse_subset(args.plates_subset)
        result = render_plates(
            plates_path,
            repo_root=ROOT,
            subset=subset,
            workers=args.workers,
            base_seed=args.seed,
            check_key=True,
        )
    except (MissingApiKeyError, ValueError, RuntimeError) as exc:
        print(f"FAIL render_stills: {exc}", file=sys.stderr)
        return 1

    print(
        f"PASS render_stills: rendered={len(result['rendered'])} "
        f"skipped={len(result['skipped'])} waves={result['waves']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
