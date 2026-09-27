#!/usr/bin/env python3
"""Author ch02 tip cut v2: in-range inventory, ~6s holds, no foreign-geography alts.

Replaces tip use of author_ch02_auto_cut (hold-latest + D5 cap thrash).
Keeps existing sound YAMLs; writes movie/ch02_fresh_*_cut_v2.yaml and updates
movie/ch02_master.yaml to pin fresh_v2.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import yaml

from cut_timing import build_spoken_spine, collect_pre_rolls

ROOT = Path(__file__).resolve().parents[1]
TARGET_HOLD = 6.0
MAX_HOLD = 8.0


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
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.dump(data, sort_keys=False, allow_unicode=True, width=100))
    print(f"wrote {path.relative_to(ROOT)}")


def literal_phrase(text: str, n: int = 12) -> str:
    t = " ".join((text or "").split())
    words = t.split()
    return " ".join(words[: min(n, len(words))])


def append_new_plates(plates_pkg: dict, units: list[dict]) -> int:
    """Register newly harvested stills that exist on disk but are missing from YAML."""
    existing = {p["id"] for p in plates_pkg["plates"]}
    staged = set(plates_pkg.get("stageable_units") or [])
    added = 0
    still_dir = ROOT / "out/ch02/stills"
    for still in sorted(still_dir.glob("plate_S*.png")):
        pid = still.stem
        if pid in existing:
            continue
        # plate_S257_1 / plate_S8_2 -> source unit n
        try:
            n = int(pid.split("_")[1][1:])
        except (IndexError, ValueError):
            continue
        u = units[n - 1]
        if u["bucket"] != "description":
            # supplemental angle may stage a nearby description; still require desc source
            continue
        phrase = literal_phrase(u["text"])
        if phrase not in u["text"]:
            nt = u["text"]
            w = nt.split()
            phrase = " ".join(w[: min(8, len(w))])
            if phrase not in nt:
                phrase = nt.strip()[:40]
        entry = {
            "id": pid,
            "source_unit_n": n,
            "source_unit_id": u["id"],
            "bucket": "description",
            "stages_phrase": phrase,
            "description_text": " ".join(u["text"].split()),
            "framing": "Medium cinematic still, grounded location light",
            "prompt": (
                f'Medium cinematic still staging: "{phrase}". '
                f"Wider context: {' '.join(u['text'].split())}"
            ),
            "reference_images": [],
            "still_path": f"out/ch02/stills/{pid}.png",
            "reuse_of": None,
            "generator": "cursor_generate_image",
            "aspect_ratio": "16:9",
        }
        plates_pkg["plates"].append(entry)
        existing.add(pid)
        staged.add(n)
        added += 1
    plates_pkg["plates"].sort(key=lambda p: (p["source_unit_n"], p["id"]))
    plates_pkg["stageable_units"] = sorted(staged)
    plates_pkg["plate_count"] = len(plates_pkg["plates"])
    return added


def plates_for_segment(
    plates: list[dict], lo: int, hi: int
) -> list[dict]:
    """In-range plates only — never borrow foreign-geography inventory."""
    return [p for p in plates if lo <= int(p["source_unit_n"]) <= hi]


def pick_plate(
    available: list[dict],
    t: float,
    spoken_n: int,
    last_id: str | None,
    cycle_i: int,
) -> tuple[dict, str]:
    """Prefer plate whose source is closest at-or-before spoken_n; else rotate."""
    due = [p for p in available if int(p["source_unit_n"]) <= spoken_n]
    if due:
        # latest due plate (event just staged)
        best = max(due, key=lambda p: int(p["source_unit_n"]))
        # if we've been on it, rotate to another due plate for angle change
        peers = [p for p in due if abs(int(p["source_unit_n"]) - int(best["source_unit_n"])) <= 40]
        if last_id and len(peers) > 1:
            others = [p for p in peers if p["id"] != last_id]
            if others:
                best = others[cycle_i % len(others)]
                return best, f"same-scene angle change under VO near S{spoken_n} (D11)"
        return best, f"hold inventory staging S{best['source_unit_n']} under spoken S{spoken_n}"
    # nothing due yet — use earliest in-range as place establish
    best = available[cycle_i % len(available)]
    return best, f"establish in-range place inventory ({best['id']}) under early spoken S{spoken_n}"


def author_shots(
    spine: list[dict],
    available: list[dict],
    lo: int,
    hi: int,
) -> list[dict]:
    if not available:
        raise SystemExit(f"no in-range plates for S{lo}-S{hi} — harvest first")
    shots: list[dict] = []
    # absolute times along spine
    # spine entries: n, start, end, duration (via cut_timing)
    total = spine[-1]["end"]
    t = 0.0
    last_id = None
    cycle_i = 0
    # map time -> spoken n
    def spoken_at(tt: float) -> int:
        for s in spine:
            if s["start"] - 1e-6 <= tt < s["end"] - 1e-6 or (
                tt >= spine[-1]["start"] and s is spine[-1]
            ):
                if s["start"] <= tt <= s["end"] + 1e-6:
                    return int(s["n"])
        # fallback nearest
        for s in spine:
            if tt < s["end"]:
                return int(s["n"])
        return int(spine[-1]["n"])

    while t < total - 1e-6:
        sn = spoken_at(t)
        plate, why = pick_plate(available, t, sn, last_id, cycle_i)
        # hold until next plate due, or TARGET_HOLD, capped by MAX_HOLD and remaining
        remaining = total - t
        hold = min(TARGET_HOLD, remaining, MAX_HOLD)
        # extend slightly if next event plate is soon
        next_due = [
            p
            for p in available
            if int(p["source_unit_n"]) > sn
            and int(p["source_unit_n"]) <= hi
        ]
        if next_due:
            nd = min(next_due, key=lambda p: int(p["source_unit_n"]))
            # find start time of first spoken >= nd source
            nd_n = int(nd["source_unit_n"])
            # time when we first reach a spoken unit >= nd_n (or the spoken after desc)
            for s in spine:
                if int(s["n"]) >= nd_n:
                    until = s["start"] - t
                    if 2.0 <= until <= MAX_HOLD:
                        hold = until
                    break
        # avoid adjacent identical plate when alternatives exist
        if last_id == plate["id"] and len(available) > 1:
            alts = [p for p in available if p["id"] != last_id]
            plate = alts[cycle_i % len(alts)]
            why = f"avoid adjacent reuse; rotate to {plate['id']} under S{sn}"
        elif last_id == plate["id"] and len(available) == 1:
            # single-plate scene: longer intentional hold, still under D5
            hold = min(MAX_HOLD, remaining)
            end_t = min(t + hold, total)
            why = f"single in-range plate — intentional hold under S{sn} (harvest more angles)"
        # find which spoken unit contains t
        host = None
        for s in spine:
            if s["start"] - 1e-9 <= t < s["end"] - 1e-9 or (
                abs(t - s["start"]) < 1e-9
            ):
                host = s
                break
        if host is None:
            for s in spine:
                if t <= s["end"]:
                    host = s
                    break
        assert host is not None
        offset = max(0.0, t - host["start"])
        # end time
        end_t = min(t + hold, total)
        # through_spoken: last unit overlapping [t, end_t)
        through = host["n"]
        for s in spine:
            if s["start"] < end_t - 1e-9 and s["end"] > t + 1e-9:
                through = s["n"]
        shot: dict = {
            "plate_id": plate["id"],
            "from_spoken": int(host["n"]),
            "through_spoken": int(through),
            "why": why,
        }
        if offset > 0.05:
            shot["at_offset_seconds"] = round(offset, 3)
        # only set hold_seconds when we don't span multiple units fully via through
        # validate_cut accepts hold_seconds as duration of this shot
        shot["hold_seconds"] = round(end_t - t, 3)
        shots.append(shot)
        last_id = plate["id"]
        cycle_i += 1
        t = end_t
    return shots


def scene_brief_for(lo: int, hi: int, units: list[dict]) -> list[dict]:
    # split on scene breaks inside range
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
                    f"Directed bed S{s_lo}–S{s_hi}: picture from in-range "
                    "description inventory; change on intention ~6s."
                ),
                "picture_changes": "in-range inventory beats",
                "hold_through": "4–8s holds; never foreign-geography alts",
            }
        )
        scene += 1
    return briefs or [
        {
            "scene": 1,
            "units": [lo, hi],
            "intention": f"Directed bed S{lo}–S{hi}",
            "picture_changes": "in-range inventory",
            "hold_through": "4–8s",
        }
    ]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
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
        lo, hi = seg["unit_range"]
        old_cut_path = ROOT / seg["cut"]
        old_cut = yaml.safe_load(old_cut_path.read_text())
        sound = old_cut.get("sound") or str(old_cut_path).replace("_cut.yaml", "_sound.yaml")
        # normalize sound path relative
        if sound.startswith(str(ROOT)):
            sound = str(Path(sound).relative_to(ROOT))
        avail = plates_for_segment(plates, lo, hi)
        print(f"{seg['id']}: in-range plates={len(avail)}")
        if not avail:
            print(f"  SKIP (no inventory) — keep prior cut pin for now", file=sys.stderr)
            new_segments.append(seg)
            continue
        spoken_ns = {
            n
            for n, u in enumerate(units, 1)
            if lo <= n <= hi and u["bucket"] in ("narration", "dialog")
        }
        tts = yaml.safe_load((ROOT / old_cut["tts_manifest"]).read_text())
        tts_by_n = {ln["n"]: ln for ln in tts["lines"] if ln["n"] in spoken_ns}
        # empty pre_rolls for spine build
        spine = build_spoken_spine(
            units, lo, hi, tts_by_n, {}, ffprobe_duration, ROOT
        )
        shots = author_shots(spine, avail, lo, hi)
        pkg = f"{seg['id']}_cut_v2"
        cut = {
            "package_id": pkg,
            "unit_range": [lo, hi],
            "plates": "movie/ch02_plates_auto.yaml",
            "tts_manifest": old_cut["tts_manifest"],
            "buckets": "movie/ch02_buckets_v1.yaml",
            "sound": sound if isinstance(sound, str) else f"movie/{seg['id']}_sound.yaml",
            "scene_brief": scene_brief_for(lo, hi, units),
            "notes": (
                "Directed v2 after production audit: in-range plates only, "
                "~6s holds, no foreign-geography D5 thrash."
            ),
            "shots": shots,
        }
        cut_rel = f"movie/{seg['id']}_cut_v2.yaml"
        anim = f"out/video/{seg['id']}_v2.mp4"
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
        "version_out": "out/video/ch02_master_fresh_v2.mp4",
        "notes": (
            "Tip is out/video/ch02_master.mp4. fresh_v2 after audit: "
            "annette TTS recast + directed cuts on harvested inventory. "
            "Do not copy to ~/Downloads/."
        ),
        "segments": new_segments,
    }
    if not args.dry_run:
        dump(ROOT / "movie/ch02_master.yaml", new_master)
    else:
        print(yaml.dump(new_master, sort_keys=False)[:800])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
