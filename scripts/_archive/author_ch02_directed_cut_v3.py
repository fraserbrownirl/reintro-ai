#!/usr/bin/env python3
"""Author ch02 tip cut v3: each plate once, place-coherent, ~4s holds.

- Never reuse a plate_id inside a segment.
- Only advance to the next unused plate whose source is ≤ current spoken n
  (latest-due chronological). Never rotate an earlier place-family back in.
- Target hold ~4s; hard ceiling MAX_HOLD (12s via cut_timing / validate).
- Fails closed if unique in-range stills cannot cover the spoken bed ≤12s —
  harvest more before cutting.
"""

from __future__ import annotations

import argparse
import math
import subprocess
import sys
from pathlib import Path

import yaml

from cut_timing import MAX_HOLD_SECONDS, build_spoken_spine

ROOT = Path(__file__).resolve().parents[1]
TARGET_HOLD = 4.0
# Prefer short holds; when inventory is tight, fair-share may rise toward D5.


def ffprobe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    ).strip()
    return float(out)


def dump(path: Path, data: dict) -> None:
    path = path if path.is_absolute() else ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.dump(data, sort_keys=False, allow_unicode=True, width=100))
    print(f"wrote {path.relative_to(ROOT)}")


def append_new_plates(plates_pkg: dict, units: list[dict]) -> int:
    """Register stills on disk that are missing from YAML."""
    existing = {p["id"] for p in plates_pkg["plates"]}
    staged = set(plates_pkg.get("stageable_units") or [])
    added = 0
    still_dir = ROOT / "out/ch02/stills"
    for still in sorted(still_dir.glob("plate_S*.png")):
        pid = still.stem
        if pid in existing:
            continue
        try:
            n = int(pid.split("_")[1][1:])
        except (IndexError, ValueError):
            continue
        u = units[n - 1]
        if u["bucket"] != "description":
            continue
        words = " ".join(u["text"].split()).split()
        phrase = " ".join(words[: min(12, len(words))])
        if phrase not in u["text"]:
            phrase = u["text"].strip()[:40]
        plates_pkg["plates"].append(
            {
                "id": pid,
                "source_unit_n": n,
                "source_unit_id": u["id"],
                "bucket": "description",
                "stages_phrase": phrase,
                "description_text": " ".join(u["text"].split()),
                "framing": "Medium cinematic still, grounded location light",
                "prompt": f'Medium cinematic still staging: "{phrase}".',
                "reference_images": [],
                "still_path": f"out/ch02/stills/{pid}.png",
                "reuse_of": None,
                "generator": "cursor_generate_image",
                "aspect_ratio": "16:9",
            }
        )
        existing.add(pid)
        staged.add(n)
        added += 1
    plates_pkg["plates"].sort(key=lambda p: (p["source_unit_n"], p["id"]))
    plates_pkg["stageable_units"] = sorted(staged)
    plates_pkg["plate_count"] = len(plates_pkg["plates"])
    return added


def usable_plates(plates: list[dict], lo: int, hi: int) -> list[dict]:
    """In-range plates with still files — never foreign geography."""
    out = []
    for p in plates:
        n = int(p["source_unit_n"])
        if not (lo <= n <= hi):
            continue
        if not (ROOT / p["still_path"]).is_file():
            continue
        out.append(p)
    out.sort(key=lambda p: (int(p["source_unit_n"]), p["id"]))
    return out


def spoken_at(spine: list[dict], tt: float) -> int:
    for s in spine:
        if s["start"] - 1e-6 <= tt <= s["end"] + 1e-6:
            return int(s["n"])
    for s in spine:
        if tt < s["end"]:
            return int(s["n"])
    return int(spine[-1]["n"])


def host_at(spine: list[dict], tt: float) -> dict:
    for s in spine:
        if s["start"] - 1e-9 <= tt < s["end"] - 1e-9 or abs(tt - s["start"]) < 1e-9:
            return s
    for s in spine:
        if tt <= s["end"]:
            return s
    return spine[-1]


def author_shots(spine: list[dict], available: list[dict], lo: int, hi: int) -> list[dict]:
    if not available:
        raise SystemExit(f"no usable in-range stills for S{lo}-S{hi} — harvest first")

    total = float(spine[-1]["end"])
    need = math.ceil(total / MAX_HOLD_SECONDS)
    if len(available) < need:
        raise SystemExit(
            f"S{lo}-S{hi}: bed={total:.1f}s needs ≥{need} unique plates for "
            f"≤{MAX_HOLD_SECONDS}s holds (D5), have {len(available)} with stills — harvest"
        )

    # Strict chronological forward — never rotate an earlier plate after a later one.
    unused = sorted(available, key=lambda p: (int(p["source_unit_n"]), p["id"]))
    shots: list[dict] = []
    t = 0.0
    while t < total - 1e-6:
        sn = spoken_at(spine, t)
        remaining = total - t
        plate = unused.pop(0)
        src = int(plate["source_unit_n"])
        if src <= sn:
            why = f"chronological S{src} under spoken S{sn} (once, forward-only)"
        else:
            why = (
                f"advance to next inventory S{src} under spoken S{sn} "
                f"(forward-only)"
            )

        plates_left = 1 + len(unused)
        fair = remaining / plates_left

        if unused:
            rest_cap = len(unused) * MAX_HOLD_SECONDS
            max_this = min(MAX_HOLD_SECONDS, remaining - 0.05)
            if len(available) * TARGET_HOLD >= total:
                hold = min(TARGET_HOLD, max_this, fair)
            else:
                hold = min(max(fair, TARGET_HOLD), max_this)
            leave = remaining - hold
            if leave > rest_cap + 1e-6:
                hold = remaining - rest_cap
            hold = max(0.4, min(hold, max_this))

            next_p = unused[0]
            nd_n = int(next_p["source_unit_n"])
            for s in spine:
                if int(s["n"]) >= nd_n:
                    until = s["start"] - t
                    if 0.4 < until < hold and remaining - until <= rest_cap + 1e-6:
                        hold = until
                    break
        else:
            hold = remaining
            why = f"final unique plate {plate['id']} through bed end under S{sn}"
            if hold > MAX_HOLD_SECONDS + 1e-6:
                raise SystemExit(
                    f"S{lo}-S{hi}: last plate would hold {hold:.1f}s > "
                    f"{MAX_HOLD_SECONDS}s — harvest more angles"
                )

        end_t = min(t + hold, total)
        if not unused:
            end_t = total

        host = host_at(spine, t)
        offset = max(0.0, t - host["start"])
        through = host["n"]
        for s in spine:
            if s["start"] < end_t - 1e-9 and s["end"] > t + 1e-9:
                through = s["n"]
        shot: dict = {
            "plate_id": plate["id"],
            "from_spoken": int(host["n"]),
            "through_spoken": int(through),
            "why": why,
            "hold_seconds": round(end_t - t, 3),
        }
        if offset > 0.05:
            shot["at_offset_seconds"] = round(offset, 3)
        shots.append(shot)
        t = end_t

    ids = [s["plate_id"] for s in shots]
    if len(ids) != len(set(ids)):
        raise SystemExit(f"S{lo}-S{hi}: author reused a plate — bug")
    # Forward-only: source_unit_n nondecreasing along the cut
    srcs = []
    by_id = {p["id"]: p for p in available}
    for sid in ids:
        srcs.append(int(by_id[sid]["source_unit_n"]))
    if any(srcs[i] > srcs[i + 1] for i in range(len(srcs) - 1)):
        raise SystemExit(f"S{lo}-S{hi}: cut walked inventory backwards — bug")
    return shots


def scene_brief_for(lo: int, hi: int, units: list[dict]) -> list[dict]:
    breaks = [
        i
        for i in range(lo, hi + 1)
        if units[i - 1]["text"].strip() == "* * *"
    ]
    bounds = [lo - 1] + breaks + [hi + 1]
    briefs = []
    scene = 1
    for a, b in zip(bounds, bounds[1:]):
        s_lo, s_hi = a + 1, b - 1
        if s_lo > s_hi:
            continue
        briefs.append(
            {
                "scene": scene,
                "units": [s_lo, s_hi],
                "intention": (
                    f"Directed bed S{s_lo}–S{s_hi}: each plate once, "
                    "chronological place-coherent inventory."
                ),
                "picture_changes": "next unused due description plate / ~4s cadence",
                "hold_through": "3–5s typical; never reuse; never earlier-place rotation",
            }
        )
        scene += 1
    return briefs or [
        {
            "scene": 1,
            "units": [lo, hi],
            "intention": f"Directed bed S{lo}–S{hi}",
            "picture_changes": "once-per-plate place-coherent",
            "hold_through": "3–5s",
        }
    ]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--segment", action="append", default=[], help="segment id filter")
    args = ap.parse_args()

    master = yaml.safe_load((ROOT / "movie/ch02_master.yaml").read_text())
    units = yaml.safe_load((ROOT / "movie/ch02_buckets_v1.yaml").read_text())["units"]
    plates_path = ROOT / "movie/ch02_plates_auto.yaml"
    plates_pkg = yaml.safe_load(plates_path.read_text())
    added = append_new_plates(plates_pkg, units)
    print(f"appended {added} newly harvested plates")
    if not args.dry_run:
        dump(plates_path, plates_pkg)

    plates = plates_pkg["plates"]
    new_segments = []
    for seg in master["segments"]:
        if args.segment and seg["id"] not in args.segment:
            new_segments.append(seg)
            continue
        lo, hi = seg["unit_range"]
        old_cut_path = ROOT / seg["cut"]
        old_cut = yaml.safe_load(old_cut_path.read_text())
        sound = old_cut.get("sound") or str(old_cut_path).replace("_cut.yaml", "_sound.yaml")
        if isinstance(sound, str) and sound.startswith(str(ROOT)):
            sound = str(Path(sound).relative_to(ROOT))
        avail = usable_plates(plates, lo, hi)
        print(f"{seg['id']}: usable in-range stills={len(avail)}")
        spoken_ns = {
            n
            for n, u in enumerate(units, 1)
            if lo <= n <= hi and u["bucket"] in ("narration", "dialog")
        }
        tts = yaml.safe_load((ROOT / old_cut["tts_manifest"]).read_text())
        tts_by_n = {ln["n"]: ln for ln in tts["lines"] if ln["n"] in spoken_ns}
        spine = build_spoken_spine(
            units, lo, hi, tts_by_n, {}, ffprobe_duration, ROOT
        )
        bed = float(spine[-1]["end"])
        need = math.ceil(bed / MAX_HOLD_SECONDS)
        print(f"  bed={bed:.1f}s need≥{need} for D5")
        try:
            shots = author_shots(spine, avail, lo, hi)
        except SystemExit as e:
            print(f"  BLOCKED: {e}", file=sys.stderr)
            if args.dry_run:
                new_segments.append(seg)
                continue
            return 1
        holds = [s["hold_seconds"] for s in shots]
        print(
            f"  shots={len(shots)} hold p50={sorted(holds)[len(holds)//2]:.2f} "
            f"max={max(holds):.2f}"
        )
        cut = {
            "package_id": f"{seg['id']}_cut_v3",
            "unit_range": [lo, hi],
            "plates": "movie/ch02_plates_auto.yaml",
            "tts_manifest": old_cut["tts_manifest"],
            "buckets": "movie/ch02_buckets_v1.yaml",
            "sound": sound if isinstance(sound, str) else f"movie/{seg['id']}_sound.yaml",
            "scene_brief": scene_brief_for(lo, hi, units),
            "notes": (
                "Directed v3: each plate once, place-coherent chronological, "
                "~4s holds, no earlier-place rotation, no foreign-geography."
            ),
            "shots": shots,
        }
        cut_rel = f"movie/{seg['id']}_cut_v3.yaml"
        anim = f"out/video/{seg['id']}_v3.mp4"
        if not args.dry_run:
            dump(ROOT / cut_rel, cut)
            r = subprocess.run(
                ["python3", str(ROOT / "scripts/validate_cut.py"), "--cut", cut_rel],
                cwd=ROOT,
            )
            if r.returncode != 0:
                print(f"FAIL validate_cut {cut_rel}", file=sys.stderr)
                return 1
        new_segments.append(
            {
                "id": seg["id"],
                "unit_range": [lo, hi],
                "cut": cut_rel,
                "animatic": anim,
            }
        )

    new_master = {
        "package_id": "ch02_fresh_master",
        "chapter": 2,
        "out": "out/video/ch02_master.mp4",
        "version_out": "out/video/ch02_master_fresh_v4.mp4",
        "notes": (
            "Tip is out/video/ch02_master.mp4. fresh_v4: once-per-plate "
            "place-coherent directed cuts (~4s), expanded inventory. "
            "Do not copy to ~/Downloads/."
        ),
        "segments": new_segments,
    }
    if not args.dry_run:
        dump(ROOT / "movie/ch02_master.yaml", new_master)
    else:
        print(yaml.dump(new_master, sort_keys=False)[:600])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
