#!/usr/bin/env python3
"""Author ch02 cut+sound packages: hold the latest plate under spoken units."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def dump(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.dump(data, sort_keys=False, allow_unicode=True, width=100))
    print(f"wrote {path.relative_to(ROOT)}")


def build_shots(
    lo: int,
    hi: int,
    spoken_ns: list[int],
    by_n_plate: dict[int, str],
    fallback_plate: str,
) -> list[dict]:
    current = fallback_plate
    for n in range(1, spoken_ns[0] + 1):
        if n in by_n_plate:
            current = by_n_plate[n]
    for n in range(lo, spoken_ns[0] + 1):
        if n in by_n_plate:
            current = by_n_plate[n]

    shots: list[dict] = []
    run_start = spoken_ns[0]
    prev = None
    for n in spoken_ns:
        new_plate = None
        start_scan = (prev + 1) if prev is not None else lo
        for k in range(start_scan, n + 1):
            if k in by_n_plate:
                new_plate = by_n_plate[k]
        if new_plate and new_plate != current:
            if prev is not None:
                shots.append(
                    {
                        "plate_id": current,
                        "from_spoken": run_start,
                        "through_spoken": prev,
                        "why": "Auto hold prior plate under spoken bed.",
                    }
                )
            current = new_plate
            run_start = n
        prev = n
    shots.append(
        {
            "plate_id": current,
            "from_spoken": run_start,
            "through_spoken": spoken_ns[-1],
            "why": "Auto hold plate through end of package spoken bed.",
        }
    )
    return [s for s in shots if s["through_spoken"] >= s["from_spoken"]]


def main() -> int:
    units = yaml.safe_load((ROOT / "movie/ch02_buckets_v1.yaml").read_text())["units"]
    plates = yaml.safe_load((ROOT / "movie/ch02_plates_auto.yaml").read_text())["plates"]
    by_n_plate = {p["source_unit_n"]: p["id"] for p in plates}
    fallback = plates[0]["id"]

    breaks = [i + 1 for i, u in enumerate(units) if u["text"].strip() == "* * *"]
    bounds = [0] + breaks + [len(units) + 1]
    ranges: list[tuple[int, int]] = []
    for a, b in zip(bounds, bounds[1:]):
        lo, hi = a + 1, b - 1
        if lo <= hi:
            ranges.append((lo, hi))

    merged: list[tuple[int, int]] = []
    for lo, hi in ranges:
        if merged and (hi - lo + 1) < 30:
            plo, _ = merged[-1]
            merged[-1] = (plo, hi)
        else:
            merged.append((lo, hi))

    final: list[tuple[int, int]] = []
    for lo, hi in merged:
        if hi - lo + 1 <= 160:
            final.append((lo, hi))
        else:
            mid = lo + (hi - lo) // 2
            final.append((lo, mid))
            final.append((mid + 1, hi))

    master_segments = []
    for lo, hi in final:
        pkg = f"ch02_fresh_s{lo:03d}-{hi:03d}"
        spoken_ns = [
            n
            for n in range(lo, hi + 1)
            if units[n - 1]["bucket"] in ("narration", "dialog")
        ]
        if not spoken_ns:
            continue
        shots = build_shots(lo, hi, spoken_ns, by_n_plate, fallback)
        cut = {
            "package_id": f"{pkg}_cut",
            "unit_range": [lo, hi],
            "plates": "movie/ch02_plates_auto.yaml",
            "tts_manifest": "data/tts/ch02_fresh_v1_manifest.yaml",
            "buckets": "movie/ch02_buckets_v1.yaml",
            "sound": f"movie/{pkg}_sound.yaml",
            "scene_brief": [
                {
                    "scene": 1,
                    "units": [lo, hi],
                    "intention": "Auto illustrated bed — picture changes when description plates fire.",
                    "picture_changes": "description-driven",
                    "hold_through": "Hold each plate under following narration/dialog until the next plate.",
                }
            ],
            "shots": shots,
        }
        sound = {
            "package_id": f"{pkg}_sound",
            "unit_range": [lo, hi],
            "generator": "procedural_ffmpeg",
            "beds": [
                {
                    "id": f"{pkg}_bed",
                    "from_spoken": spoken_ns[0],
                    "through_spoken": spoken_ns[-1],
                    "path": "audio/ch02/ambience/soft_room.wav",
                    "recipe": "soft_room",
                    "level_db": -24,
                    "fade_in": 0.7,
                    "fade_out": 0.9,
                    "loop": True,
                    "duration_seconds": 30,
                    "prompt": "Soft looping room tone — no music, no speech.",
                    "why": "Neutral bed under auto cut.",
                }
            ],
            "hits": [],
        }
        cut_path = ROOT / f"movie/{pkg}_cut.yaml"
        sound_path = ROOT / f"movie/{pkg}_sound.yaml"
        dump(cut_path, cut)
        dump(sound_path, sound)
        # Gate before tip master write — fail closed
        for cmd in (
            ["python3", str(ROOT / "scripts/validate_cut.py"), "--cut", str(cut_path)],
            ["python3", str(ROOT / "scripts/validate_sound.py"), "--cut", str(cut_path)],
        ):
            r = subprocess.run(cmd, cwd=ROOT)
            if r.returncode != 0:
                print(
                    f"FAIL: {cmd[-1]} did not validate — refusing tip master write",
                    file=sys.stderr,
                )
                return 1
        master_segments.append(
            {
                "id": pkg,
                "animatic": f"out/video/{pkg}.mp4",
                "cut": f"movie/{pkg}_cut.yaml",
            }
        )

    master = {
        "movie_id": "ch02_master",
        "version": "fresh_v1",
        "tip": "out/video/ch02_master.mp4",
        "pin": "out/video/ch02_master_fresh_v1.mp4",
        "segments": master_segments,
    }
    # Single canonical tip master; fresh_master is generated alias (same bytes)
    dump(ROOT / "movie/ch02_master.yaml", master)
    dump(ROOT / "movie/ch02_fresh_master.yaml", master)
    print(f"packages={len(master_segments)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
