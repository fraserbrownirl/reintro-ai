#!/usr/bin/env python3
"""Retime a directed cut onto the speech that is on disk now.

Shot choice stays. hold_seconds and at_offset_seconds were measured against
the clips that built the timeline beside the cut. A new voice changes those
clip lengths, and absolute holds then run past the line they were cut to.
This maps each shot through the old spine onto the spine the assembler will
build from the current manifest.

  python3 scripts/retime_cut.py \\
    --cut movie/ch01_fresh_s001-022_cut_v1.yaml \\
    --timeline movie/ch01_fresh_s001-022_timeline_v1.yaml \\
    --out movie/ch01_fresh_s001-022_cut_v2.yaml
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import yaml

from assemble_segment_animatic import ffprobe_duration
from cut_timing import build_spoken_spine, collect_pre_rolls

ROOT = Path(__file__).resolve().parents[1]


def _resolve(path: Path) -> Path:
    return path if path.is_absolute() else ROOT / path


def _unit_at(t: float, spine: list[dict]) -> dict:
    for seg in spine:
        if float(seg["start"]) - 1e-6 <= t <= float(seg["end"]) + 1e-6:
            return seg
    if t < float(spine[0]["start"]):
        return spine[0]
    return spine[-1]


def _land_dropped(seg: dict, old_spine: list[dict], new_by_n: dict[int, dict]) -> float:
    """A time inside a unit that left the spoken bed lands on the next spoken
    start, or the previous spoken end when the bed ends there."""
    for nxt in old_spine:
        if nxt["n"] in new_by_n and float(nxt["start"]) >= float(seg["end"]) - 1e-6:
            return float(new_by_n[nxt["n"]]["start"])
    for prev in reversed(old_spine):
        if prev["n"] in new_by_n and float(prev["end"]) <= float(seg["start"]) + 1e-6:
            return float(new_by_n[prev["n"]]["end"])
    raise SystemExit(f"S{seg['n']} left the spoken bed and nothing remains to land on")


def _warp(t: float, old_spine: list[dict], new_by_n: dict[int, dict]) -> float:
    if not old_spine:
        raise SystemExit("timeline spine is empty")
    if t <= float(old_spine[0]["start"]):
        seg = old_spine[0]
        if seg["n"] not in new_by_n:
            return _land_dropped(seg, old_spine, new_by_n)
        return float(new_by_n[seg["n"]]["start"])
    for seg in old_spine:
        if float(seg["start"]) - 1e-6 <= t <= float(seg["end"]) + 1e-6:
            if seg["n"] not in new_by_n:
                return _land_dropped(seg, old_spine, new_by_n)
            span = float(seg["end"]) - float(seg["start"])
            frac = 0.0 if span <= 1e-6 else (t - float(seg["start"])) / span
            frac = min(1.0, max(0.0, frac))
            nxt = new_by_n[seg["n"]]
            return float(nxt["start"]) + frac * (float(nxt["end"]) - float(nxt["start"]))
    last = old_spine[-1]
    if last["n"] not in new_by_n:
        return _land_dropped(last, old_spine, new_by_n)
    return float(new_by_n[last["n"]]["end"])


def retime(cut: dict, old_spine: list[dict], units: list[dict], tts_by_n: dict) -> dict:
    lo, hi = cut["unit_range"]
    pre_rolls = collect_pre_rolls(cut["shots"])
    new_spine = build_spoken_spine(
        units, lo, hi, tts_by_n, pre_rolls, ffprobe_duration, ROOT
    )
    new_by_n = {s["n"]: s for s in new_spine}
    old_by_n = {s["n"]: s for s in old_spine}
    missing = [n for n in new_by_n if n not in old_by_n]
    if missing:
        raise SystemExit(f"timeline spine has no S{missing[0]} — cannot retime")

    out = dict(cut)
    shots = []
    for sh in cut["shots"]:
        fn = sh["from_spoken"]
        if fn not in old_by_n:
            raise SystemExit(f"shot {sh.get('plate_id')} from_spoken S{fn} is not on the spine")
        old_start = float(old_by_n[fn]["start"]) + float(sh.get("at_offset_seconds") or 0.0)
        old_end = old_start + float(sh["hold_seconds"])
        new_start = _warp(old_start, old_spine, new_by_n)
        new_end = _warp(old_end, old_spine, new_by_n)
        hold = new_end - new_start
        if fn not in new_by_n:
            if hold < 0.05:
                continue
            fn = _unit_at(new_start, new_spine)["n"]
        offset = new_start - float(new_by_n[fn]["start"])
        if offset < 0 and offset > -0.02:
            hold += offset
            offset = 0.0
        if hold < 0.05:
            raise SystemExit(
                f"{sh.get('plate_id')}: retimed hold {hold:.3f}s collapsed"
            )
        nxt = dict(sh)
        nxt["from_spoken"] = fn
        tn = sh.get("through_spoken", fn)
        if tn not in new_by_n:
            nxt["through_spoken"] = _unit_at(max(new_start, new_end - 1e-3), new_spine)["n"]
        nxt["at_offset_seconds"] = round(offset, 3)
        nxt["hold_seconds"] = round(hold, 3)
        shots.append(nxt)
    out["shots"] = shots
    note = (out.get("notes") or "").rstrip()
    stamp = "Holds retimed onto the current TTS clips. Plate choice is unchanged."
    if stamp not in note:
        out["notes"] = (note + " " + stamp).strip()
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cut", type=Path, required=True)
    ap.add_argument("--timeline", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    cut_path = _resolve(args.cut)
    timeline_path = _resolve(args.timeline)
    out_path = _resolve(args.out)
    cut = yaml.safe_load(cut_path.read_text())
    timeline = yaml.safe_load(timeline_path.read_text())
    old_spine = timeline.get("spine") or []
    units = yaml.safe_load((ROOT / cut["buckets"]).read_text())["units"]
    tts = yaml.safe_load((ROOT / cut["tts_manifest"]).read_text())
    tts_by_n = {ln["n"]: ln for ln in tts["lines"]}
    retimed = retime(cut, old_spine, units, tts_by_n)
    pkg = retimed.get("package_id") or ""
    ver = re.search(r"(_v\d+)$", out_path.stem)
    if ver and pkg:
        retimed["package_id"] = re.sub(r"_v\d+$", ver.group(1), pkg)
    elif pkg.endswith("_v1"):
        retimed["package_id"] = pkg[:-3] + "_v2"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        yaml.safe_dump(retimed, sort_keys=False, allow_unicode=True, width=100)
    )
    print(f"wrote {out_path.relative_to(ROOT)} ({len(retimed['shots'])} shots)")


if __name__ == "__main__":
    main()
