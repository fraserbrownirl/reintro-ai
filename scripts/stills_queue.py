#!/usr/bin/env python3
"""Chapter stills work queue — the one queue for GenerateImage workers.

The authoritative state is the repo itself: a plate is owed iff its record in
movie/ch{NN}_plates.yaml has no non-empty still at its `still_path`. This tool
adds only the two things the disk cannot express — short-lived worker claims
(so parallel workers never collide) and fail marks (so a poisoned prompt does
not wedge the queue) — in out/ch{NN}/stills_queue_state.json. Claims expire on
their own, so a dead worker releases its work without anyone noticing it died.

Workers loop (always declare which model you generate on):
  python3 scripts/stills_queue.py --chapter 5 next --claim <worker> --model <slug>
  # GenerateImage(description=prompt, aspect_ratio=16:9,
  #               reference_image_paths=reference_images)
  # A later plate of a locked scene is not served, and copy refuses it, until
  # reference_images includes that scene's first still.
  python3 scripts/stills_queue.py --chapter 5 copy <asset.png> <plate_id>
  # on repeated generation failure (moderation refusal, connection death):
  python3 scripts/stills_queue.py --chapter 5 fail <plate_id> --reason "..." --model <slug>

Failure is a routing event, not a stall: `fail` records which model gave up,
and `next` re-serves that plate to any worker on a model that has NOT yet
refused it. A prompt one model's moderation blocks gets a second opinion from
the next model automatically; only a plate every model has refused stays
parked (clear with `retry-failed` after editing the prompt).

A derivation whose anchor still is not on disk yet is `blocked`, not owed —
it becomes servable the moment its anchor lands.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
_ARTIFACT_ROOT: Path | None = None

from workroot import add_work_argument, resolve_work  # noqa: E402


def artifact_root() -> Path:
    """Tests monkeypatch ROOT. A --work flag sets _ARTIFACT_ROOT instead."""
    return ROOT if _ARTIFACT_ROOT is None else _ARTIFACT_ROOT

CLAIM_TTL_SECONDS = 15 * 60  # a worker that goes quiet releases its plate


def _plates_path(chapter: int) -> Path:
    return artifact_root() / f"movie/ch{chapter:02d}_plates.yaml"


def _state_path(chapter: int) -> Path:
    return artifact_root() / f"out/ch{chapter:02d}/stills_queue_state.json"


class _Locked:
    """Exclusive lock around every state read-modify-write."""

    def __init__(self, chapter: int):
        self._lock_path = _state_path(chapter).with_suffix(".lock")

    def __enter__(self):
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        self._f = open(self._lock_path, "w")
        fcntl.flock(self._f.fileno(), fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        fcntl.flock(self._f.fileno(), fcntl.LOCK_UN)
        self._f.close()


def _load_state(chapter: int) -> dict:
    p = _state_path(chapter)
    if p.is_file():
        state = json.loads(p.read_text())
    else:
        state = {"claims": {}, "failed": {}}
    now = time.time()
    state["claims"] = {
        pid: c
        for pid, c in state["claims"].items()
        if now - c["ts"] < CLAIM_TTL_SECONDS
    }
    for entry in state["failed"].values():
        entry.setdefault("models", [])
    return state


def _save_state(chapter: int, state: dict) -> None:
    p = _state_path(chapter)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, indent=1))


def _load_plates(chapter: int) -> list[dict]:
    return yaml.safe_load(_plates_path(chapter).read_text())["plates"]


def _delivered(plate: dict) -> bool:
    sp = ROOT / plate["still_path"]
    return sp.is_file() and sp.stat().st_size > 0


def _refs_ready(plate: dict) -> bool:
    return all(
        (ROOT / r if not os.path.isabs(r) else Path(r)).is_file()
        for r in plate.get("reference_images") or []
    )


def _scene_root(plates: list[dict], scene: str) -> dict | None:
    """The scene's first still. Later images are generated from it, not beside it."""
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
    return min(anchors, key=lambda p: (int(p.get("source_unit_n") or 10**9), p["id"]))


def _free_roll(plate: dict, plates: list[dict]) -> bool:
    """A later image of a locked scene with no path back to its first still.

    Serving it is how one field becomes a nightclub, a coast, and a colosseum.
    A rendered page is not a photograph of the place. A second anchor may
    change the moment; it still has to name the first still. Any other later
    plate names that still in derived_from.
    """
    if plate.get("screen") is True:
        return False
    if (plate.get("inventory_kind") or "") == "source_figure":
        return False
    scene = plate.get("scene")
    if not scene:
        return False
    root = _scene_root(plates, str(scene))
    if root is None or root["id"] == plate["id"]:
        return False
    if plate.get("anchor"):
        root_still = str(root.get("still_path") or "")
        refs = [str(r) for r in (plate.get("reference_images") or [])]
        return root_still not in refs
    if not plate.get("derived_from"):
        return True
    root_still = str(root.get("still_path") or "")
    refs = [str(r) for r in (plate.get("reference_images") or [])]
    return root_still not in refs


def _census(chapter: int, state: dict) -> dict:
    plates = _load_plates(chapter)
    delivered, owed, blocked, failed, free = [], [], [], [], []
    for p in plates:
        if _delivered(p):
            delivered.append(p)
        elif _free_roll(p, plates):
            free.append(p)
        elif p["id"] in state["failed"]:
            failed.append(p)
        elif _refs_ready(p):
            owed.append(p)
        else:
            blocked.append(p)
    return {
        "plates": plates,
        "delivered": delivered,
        "owed": owed,
        "blocked": blocked,
        "failed": failed,
        "free": free,
    }


def _payload(plate: dict) -> dict:
    return {
        "id": plate["id"],
        "prompt": plate["prompt"],
        "reference_images": [
            str(ROOT / r) if not os.path.isabs(r) else r
            for r in plate.get("reference_images") or []
        ],
        "aspect_ratio": "16:9",
        "still_path": plate["still_path"],
    }


def cmd_status(chapter: int) -> None:
    with _Locked(chapter):
        state = _load_state(chapter)
        c = _census(chapter, state)
        newest = max(
            ((ROOT / p["still_path"]).stat().st_mtime for p in c["delivered"]),
            default=None,
        )
    print(
        json.dumps(
            {
                "total": len(c["plates"]),
                "delivered": len(c["delivered"]),
                "owed": len(c["owed"]),
                "blocked": len(c["blocked"]),
                "free_rolls": [p["id"] for p in c["free"]],
                "failed": sorted(state["failed"]),
                "failed_models": {
                    pid: entry["models"] for pid, entry in state["failed"].items()
                },
                "claims": {pid: cl["worker"] for pid, cl in state["claims"].items()},
                "newest_still_age_s": (
                    round(time.time() - newest) if newest else None
                ),
            }
        )
    )


def cmd_next(chapter: int, worker: str, model: str) -> None:
    with _Locked(chapter):
        state = _load_state(chapter)
        c = _census(chapter, state)
        retry = False
        pick = next(
            (p for p in c["owed"] if p["id"] not in state["claims"]), None
        )
        if pick is None:
            # Cross-model retry: a failed plate is fair game for any model
            # that has not refused it yet.
            pick = next(
                (
                    p
                    for p in c["failed"]
                    if p["id"] not in state["claims"]
                    and model not in state["failed"][p["id"]]["models"]
                    and _refs_ready(p)
                ),
                None,
            )
            retry = pick is not None
        if pick is None:
            print(
                json.dumps(
                    {
                        "done": not c["owed"]
                        and not c["blocked"]
                        and not c["failed"]
                        and not c["free"],
                        "owed": len(c["owed"]),
                        "blocked": len(c["blocked"]),
                        "free_rolls": len(c["free"]),
                        "failed": len(c["failed"]),
                        "note": (
                            "later plates of a locked scene are not served until "
                            "reference_images includes the scene's first still"
                            if c["free"]
                            else "nothing unclaimed servable for this model"
                        ),
                    }
                )
            )
            return
        state["claims"][pick["id"]] = {
            "worker": worker,
            "model": model,
            "ts": time.time(),
        }
        _save_state(chapter, state)
        payload = _payload(pick)
        if retry:
            payload["retry_after_refusal_by"] = state["failed"][pick["id"]]["models"]
    print(json.dumps(payload))


def cmd_copy(chapter: int, asset: str, plate_id: str) -> None:
    with _Locked(chapter):
        plates = {p["id"]: p for p in _load_plates(chapter)}
        plate = plates[plate_id]
        if _free_roll(plate, list(plates.values())):
            root = _scene_root(list(plates.values()), str(plate.get("scene")))
            root_id = root["id"] if root else "?"
            if not plate.get("anchor") and not plate.get("derived_from"):
                raise SystemExit(
                    f"{plate_id}: not copied — no derived_from. "
                    f"Generate it from {root_id}; do not land a fresh roll."
                )
            raise SystemExit(
                f"{plate_id}: not copied — scene {plate.get('scene')} opens on "
                f"{root_id} and this still does not name it. "
                f"Generate it from that still; do not land a fresh roll."
            )
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/copy_generated_asset.py"),
                asset,
                plate["still_path"],
            ],
            check=True,
        )
        dest = ROOT / plate["still_path"]
        if not dest.is_file() or dest.stat().st_size == 0:
            raise SystemExit(f"copy failed or zero size: {dest}")
        state = _load_state(chapter)
        state["claims"].pop(plate_id, None)
        state["failed"].pop(plate_id, None)
        _save_state(chapter, state)
        c = _census(chapter, state)
    print(
        json.dumps(
            {
                "copied": plate_id,
                "size": dest.stat().st_size,
                "owed": len(c["owed"]),
                "blocked": len(c["blocked"]),
            }
        )
    )


def cmd_release(chapter: int, plate_id: str) -> None:
    with _Locked(chapter):
        state = _load_state(chapter)
        had = state["claims"].pop(plate_id, None)
        _save_state(chapter, state)
    print(json.dumps({"released": plate_id, "was_claimed": bool(had)}))


def cmd_fail(chapter: int, plate_id: str, reason: str, model: str) -> None:
    with _Locked(chapter):
        state = _load_state(chapter)
        state["claims"].pop(plate_id, None)
        entry = state["failed"].setdefault(
            plate_id, {"reason": reason, "ts": time.time(), "models": []}
        )
        entry["reason"] = reason
        entry["ts"] = time.time()
        if model not in entry["models"]:
            entry["models"].append(model)
        _save_state(chapter, state)
    print(
        json.dumps(
            {"failed": plate_id, "reason": reason, "refused_by": entry["models"]}
        )
    )


def cmd_retry_failed(chapter: int) -> None:
    with _Locked(chapter):
        state = _load_state(chapter)
        cleared = sorted(state["failed"])
        state["failed"] = {}
        _save_state(chapter, state)
    print(json.dumps({"cleared": cleared}))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--chapter", type=int, required=True)
    add_work_argument(ap)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    p_next = sub.add_parser("next")
    p_next.add_argument("--claim", required=True, help="worker name")
    p_next.add_argument(
        "--model",
        default="unknown",
        help="model slug the worker generates on (routes cross-model retries)",
    )
    p_copy = sub.add_parser("copy")
    p_copy.add_argument("asset")
    p_copy.add_argument("plate_id")
    p_fail = sub.add_parser("fail")
    p_fail.add_argument("plate_id")
    p_fail.add_argument("--reason", default="generation failed")
    p_fail.add_argument(
        "--model",
        default="unknown",
        help="model slug that gave up on this plate",
    )
    p_rel = sub.add_parser("release")
    p_rel.add_argument("plate_id")
    sub.add_parser("retry-failed")
    args = ap.parse_args()
    global _ARTIFACT_ROOT
    _ARTIFACT_ROOT = resolve_work(args.work).root

    if args.cmd == "status":
        cmd_status(args.chapter)
    elif args.cmd == "next":
        cmd_next(args.chapter, args.claim, args.model)
    elif args.cmd == "copy":
        cmd_copy(args.chapter, args.asset, args.plate_id)
    elif args.cmd == "fail":
        cmd_fail(args.chapter, args.plate_id, args.reason, args.model)
    elif args.cmd == "release":
        cmd_release(args.chapter, args.plate_id)
    elif args.cmd == "retry-failed":
        cmd_retry_failed(args.chapter)


if __name__ == "__main__":
    main()
