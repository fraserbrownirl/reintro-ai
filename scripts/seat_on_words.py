#!/usr/bin/env python3
"""Put each selected plate on the sentence it quotes and pack holds cleanly.

Description plates take the pickup silence before the next spoken sentence.
Spoken plates take that sentence, then hold across following speech that has
no picture of its own. Photographic plates cap at MAX_HOLD_SECONDS (12s, D5);
published source figures (P13) may hold their contiguous addressed span once.

Packing invariant (fail-closed): either every spoken second of the segment is
covered with zero gaps, holds within bounds, and each plate used once, OR the
packer exits non-zero with a structured shortage naming the uncovered sentence
range and the plates it refused to reuse (D16).

Usage:
  python3 scripts/seat_on_words.py --cut <cut.yaml> --out <cut_vN.yaml>
  python3 scripts/seat_on_words.py --fixture <fixture.yaml>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

from cut_timing import (
    MAX_HOLD_SECONDS,
    MAX_PRE_ROLL,
    build_spoken_spine,
    phrase_window,
    plate_staging_unit,
)
from source_figures import merged_plates
from thresholds import threshold

ROOT = Path(__file__).resolve().parents[1]
EPS = 0.05
FLASH = threshold("hold.flash_seconds")
AUTHOR_MIN = threshold("hold.author_min")
SPOKEN = ("narration", "dialog")


class PackingShortageError(Exception):
    """Raised when honest unused inventory cannot tile the spoken bed."""

    def __init__(self, shortages: list[dict], partial_cut: dict | None = None):
        self.shortages = shortages
        self.partial_cut = partial_cut
        summary = "; ".join(
            f"S{s['spoken_units'][0]}–S{s['spoken_units'][-1]} "
            f"({s['seconds']:.2f}s uncovered, refused reuse: "
            f"{', '.join(s['refused_reuse_plates']) or 'none'})"
            if s["spoken_units"]
            else f"{s['start']:.2f}–{s['end']:.2f}s ({s['seconds']:.2f}s uncovered)"
            for s in shortages
        )
        super().__init__(f"bed shortage: {summary}")


def _hold_cap(plate: dict | None) -> float | None:
    """Published source figures hold their span once; photos cap at 12s (D5)."""
    if (plate or {}).get("inventory_kind") == "source_figure":
        return None
    return MAX_HOLD_SECONDS


def _next_spoken(units: list[dict], n: int, hi: int) -> int | None:
    for i in range(n + 1, hi + 1):
        if units[i - 1].get("bucket") in SPOKEN:
            return i
    return None


def _why(old: dict, plate: dict) -> str:
    text = (old.get("why") or "").strip()
    if text:
        return text
    phrase = (plate.get("stages_phrase") or plate.get("description_text") or "").strip()
    return phrase[:240] or "the picture this plate was harvested to show"


def plan_queues(
    cut: dict, plates: dict[str, dict], units: list[dict], spoken: set[int]
) -> tuple[dict[int, float], dict[int, list[dict]], dict[int, list[dict]], dict[str, dict]]:
    """Description plates queue on the next spoken unit. Spoken plates on their own."""
    _lo, hi = cut["unit_range"]
    old_by_pid: dict[str, dict] = {}
    selected: list[dict] = []
    seen: set[str] = set()
    for sh in cut.get("shots") or []:
        pid = sh.get("plate_id")
        if not pid or pid in seen or pid not in plates:
            continue
        seen.add(pid)
        old_by_pid[pid] = sh
        selected.append(plates[pid])
    figure_sources = {
        int(p["source_unit_n"])
        for p in selected
        if p.get("inventory_kind") == "source_figure" and p.get("source_unit_n")
    }
    selected = [
        p
        for p in selected
        if p.get("inventory_kind") == "source_figure"
        or int(p.get("source_unit_n") or 0) not in figure_sources
    ]
    pre_queue: dict[int, list[dict]] = {}
    main_queue: dict[int, list[dict]] = {}
    for plate in selected:
        src = plate_staging_unit(plate)
        bucket = units[src - 1].get("bucket") if 1 <= src <= len(units) else None
        if bucket == "description":
            nxt = _next_spoken(units, src, hi)
            if nxt is not None and nxt in spoken:
                pre_queue.setdefault(nxt, []).append(plate)
        elif src in spoken:
            main_queue.setdefault(src, []).append(plate)
    pre_rolls: dict[int, float] = {}
    for n, group in list(pre_queue.items()):
        group.sort(key=plate_staging_unit)
        figures = [p for p in group if p.get("inventory_kind") == "source_figure"]
        rest = [p for p in group if p.get("inventory_kind") != "source_figure"]
        # The screen comes first. Further angles of the same line stay; the
        # seater drops them only when sharing the window would be a flash.
        pre_queue[n] = figures + rest
        pre_rolls[n] = round(MAX_PRE_ROLL, 3)
    return pre_rolls, pre_queue, main_queue, old_by_pid


def _unit_at_time(spine: list[dict], t: float) -> dict:
    for entry in spine:
        if entry["start"] - 1e-6 <= t < entry["end"] - 1e-6:
            return entry
    return spine[-1]


def _through_unit(spine: list[dict], start: float, end: float, fallback: int) -> int:
    through = fallback
    for entry in spine:
        if entry["start"] + 1e-3 >= end:
            break
        if entry["end"] - 1e-3 > start:
            through = entry["n"]
    return through


def _word_bounds(
    shot: dict,
    plate: dict | None,
    by_n: dict[int, dict],
    units: list[dict],
) -> tuple[float, float]:
    """Return (min_end, max_start) so shifting a shot never abandons its words."""
    fn = int(shot["from_spoken"])
    src = plate_staging_unit(plate) if plate else fn
    target_n = src if src in by_n else fn
    entry = by_n[target_n]
    audio_start = float(entry.get("audio_start", entry["start"]))
    audio_end = float(entry["end"])
    phrase = str((plate or {}).get("stages_phrase") or "").strip()
    text = str(units[target_n - 1].get("text") or "") if 1 <= target_n <= len(units) else ""
    pw = phrase_window(entry, text, phrase) if phrase and text else None
    if pw is not None:
        w_start = float(pw["start"])
        w_end = float(pw["end"])
    else:
        w_start, w_end = audio_start, audio_end
    anchor_span = min(0.5, max(w_end - w_start, 0.0))
    # If pulled earlier, end must remain past the start of its phrase.
    min_end = w_start + anchor_span
    # If pushed later, start must remain before the end of its phrase.
    max_start = max(w_end - anchor_span, float(entry["start"]))
    return min_end, max_start


def pack_shots(
    shots: list[dict],
    plates: dict[str, dict],
    spine: list[dict],
    units: list[dict],
    pre_rolls: dict[int, float],
) -> list[dict]:
    """Close every gap (including >= FLASH) inside hold caps without dropping words.

    Returns a list of structured shortages if any uncovered span remains.
    """
    by_n = {s["n"]: s for s in spine}
    total_end = float(spine[-1]["end"]) if spine else 0.0
    if not shots:
        if total_end > EPS:
            return [
                {
                    "start": 0.0,
                    "end": round(total_end, 3),
                    "seconds": round(total_end, 3),
                    "spoken_units": [s["n"] for s in spine],
                    "refused_reuse_plates": [],
                }
            ]
        return []

    intervals: list[list[float]] = []
    caps: list[float | None] = []
    min_ends: list[float] = []
    max_starts: list[float] = []
    pinned_starts: list[bool] = []
    for sh in shots:
        s = float(by_n[int(sh["from_spoken"])]["start"]) + float(sh["at_offset_seconds"])
        e = s + float(sh["hold_seconds"])
        intervals.append([s, e])
        pl = plates.get(sh["plate_id"])
        caps.append(_hold_cap(pl))
        me, ms = _word_bounds(sh, pl, by_n, units)
        pinned = sh.get("pre_roll_seconds") is not None
        pinned_starts.append(pinned)
        min_ends.append(me)
        max_starts.append(s if pinned else ms)

    def room(idx: int) -> float:
        cap = caps[idx]
        if cap is None:
            return float("inf")
        return max(cap - (intervals[idx][1] - intervals[idx][0]), 0.0)

    # 1. Lead gap before the first shot.
    if intervals[0][0] > EPS:
        take = min(intervals[0][0], room(0))
        if take > 1e-6:
            intervals[0][0] -= take

    # 2. Internal gaps between shot i and shot i+1.
    for i in range(len(shots) - 1):
        gap = intervals[i + 1][0] - intervals[i][1]
        if gap <= EPS:
            continue
        remain = gap
        # 2a. Grow shot i forward up to its cap.
        take = min(remain, room(i))
        if take > 1e-6:
            intervals[i][1] += take
            remain -= take
        # 2b. Pull shots i+1..j earlier and grow shot j (keeping j's end fixed).
        for j in range(i + 1, len(shots)):
            if remain <= EPS:
                break
            rj = room(j)
            if rj <= 1e-6:
                continue
            slide_slack = float("inf")
            for m in range(i + 1, j):
                if pinned_starts[m]:
                    slide_slack = 0.0
                    break
                slide_slack = min(slide_slack, intervals[m][1] - min_ends[m])
            if pinned_starts[j]:
                slide_slack = 0.0
            max_pull = min(remain, rj, max(slide_slack, 0.0), intervals[i + 1][0])
            if max_pull <= 1e-6:
                continue
            for m in range(i + 1, j):
                intervals[m][0] -= max_pull
                intervals[m][1] -= max_pull
            intervals[j][0] -= max_pull
            remain -= max_pull
        # 2c. If still open, borrow cap room from earlier shots j <= i-1 and
        #     push shots j+1..i later (without sliding past their words).
        for j in range(i - 1, -1, -1):
            if remain <= EPS:
                break
            rj = room(j)
            if rj <= 1e-6:
                continue
            push_slack = float("inf")
            for m in range(j + 1, i + 1):
                push_slack = min(push_slack, max_starts[m] - intervals[m][0])
            max_push = min(remain, rj, max(push_slack, 0.0))
            if max_push <= 1e-6:
                continue
            intervals[j][1] += max_push
            for m in range(j + 1, i + 1):
                intervals[m][0] += max_push
                intervals[m][1] += max_push
            remain -= max_push

    # 3. Tail gap after the last shot.
    tail = total_end - intervals[-1][1]
    if tail > EPS:
        remain = tail
        take = min(remain, room(len(shots) - 1))
        if take > 1e-6:
            intervals[-1][1] += take
            remain -= take
        for j in range(len(shots) - 2, -1, -1):
            if remain <= EPS:
                break
            rj = room(j)
            if rj <= 1e-6:
                continue
            push_slack = float("inf")
            for m in range(j + 1, len(shots)):
                push_slack = min(push_slack, max_starts[m] - intervals[m][0])
            max_push = min(remain, rj, max(push_slack, 0.0))
            if max_push <= 1e-6:
                continue
            intervals[j][1] += max_push
            for m in range(j + 1, len(shots)):
                intervals[m][0] += max_push
                intervals[m][1] += max_push
            remain -= max_push

    # 4. Write normalized timestamps back onto shots.
    claimed_pre: set[int] = set()
    for i, sh in enumerate(shots):
        s, e = intervals[i]
        start_entry = _unit_at_time(spine, s)
        fn = int(start_entry["n"])
        offset = round(max(s - float(start_entry["start"]), 0.0), 3)
        hold = round(max(e - s, 0.0), 3)
        sh["from_spoken"] = fn
        sh["at_offset_seconds"] = offset
        sh["hold_seconds"] = hold
        sh["through_spoken"] = _through_unit(spine, s, e, fn)
        if fn in pre_rolls and offset <= 1e-3 and fn not in claimed_pre:
            sh["pre_roll_seconds"] = pre_rolls[fn]
            claimed_pre.add(fn)
        else:
            sh.pop("pre_roll_seconds", None)

    # 5. Collect any remaining uncovered spans (fail-closed shortage report).
    shortages: list[dict] = []

    def record_shortage(gs: float, ge: float, neighbor_ids: list[str]) -> None:
        uncovered = [
            int(entry["n"])
            for entry in spine
            if float(entry["start"]) < ge - 1e-3 and float(entry["end"]) > gs + 1e-3
        ]
        refused = sorted(dict.fromkeys(neighbor_ids))
        shortages.append(
            {
                "start": round(gs, 3),
                "end": round(ge, 3),
                "seconds": round(ge - gs, 3),
                "spoken_units": uncovered,
                "refused_reuse_plates": refused,
            }
        )

    if intervals[0][0] > EPS:
        record_shortage(0.0, intervals[0][0], [shots[0]["plate_id"]])
    for i in range(len(shots) - 1):
        gap = intervals[i + 1][0] - intervals[i][1]
        if gap > EPS:
            record_shortage(
                intervals[i][1],
                intervals[i + 1][0],
                [shots[i]["plate_id"], shots[i + 1]["plate_id"]],
            )
    if total_end - intervals[-1][1] > EPS:
        record_shortage(intervals[-1][1], total_end, [shots[-1]["plate_id"]])

    return shortages


def seat_cut(
    cut: dict,
    units: list[dict],
    spine: list[dict],
    pre_rolls: dict[int, float],
    pre_queue: dict[int, list[dict]],
    main_queue: dict[int, list[dict]],
    old_by_pid: dict[str, dict],
    *,
    plates: dict[str, dict] | None = None,
    fail_on_shortage: bool = True,
) -> dict:
    """Spine must already include `pre_rolls`. Shots tile that spine cleanly."""
    by_n = {s["n"]: s for s in spine}
    spoken_ns = [s["n"] for s in spine]
    shots: list[dict] = []
    plate_map: dict[str, dict] = dict(plates or {})
    for group in (*pre_queue.values(), *main_queue.values()):
        for pl in group:
            plate_map.setdefault(pl["id"], pl)

    def emit(plate: dict, n: int, offset: float, hold: float, through: int, pickup: bool) -> None:
        old = old_by_pid.get(plate["id"]) or {}
        row = {
            "plate_id": plate["id"],
            "from_spoken": n,
            "through_spoken": through,
            "at_offset_seconds": round(max(offset, 0.0), 3),
            "hold_seconds": round(hold, 3),
            "why": _why(old, plate),
        }
        if old.get("motion_preset"):
            row["motion_preset"] = old["motion_preset"]
        if pickup and offset <= 1e-3 and n in pre_rolls:
            row["pre_roll_seconds"] = pre_rolls[n]
        shots.append(row)

    def cap_hold(plate: dict, wanted: float) -> float:
        cap = _hold_cap(plate)
        val = max(wanted, 0.0)
        return val if cap is None else min(val, cap)

    bearers = sorted(set(main_queue) | set(pre_queue))
    total_end = by_n[spoken_ns[-1]]["end"] if spoken_ns else 0.0
    for idx, n in enumerate(bearers):
        entry = by_n[n]
        pre = float(pre_rolls.get(n) or 0.0)
        group = list(pre_queue.get(n) or [])
        t = float(entry["start"])
        nxt = next((b for b in bearers[idx + 1 :]), None)
        window_end = by_n[nxt]["start"] if nxt else total_end

        def _dist(plate: dict) -> int:
            src = plate_staging_unit(plate)
            return n - int(src) if src is not None else 99

        far = [p for p in group if _dist(p) > 2]
        near = [p for p in group if _dist(p) <= 2]
        if n in main_queue:
            screens = [
                p
                for p in (near + far)
                if p.get("inventory_kind") == "source_figure"
            ]
            pickup = (screens or far or near)[:1]
            if pickup:
                dur = min(pre, MAX_HOLD_SECONDS)
                emit(pickup[0], n, 0.0, dur, n, True)
                t = round(t + dur, 3)
        else:
            if far and not near:
                dur = min(pre, MAX_HOLD_SECONDS)
                emit(far[0], n, 0.0, dur, n, True)
                t = round(t + dur, 3)
            span = window_end - t
            while len(near) > 1 and span / len(near) < AUTHOR_MIN - 1e-6:
                near = near[:1] if span < AUTHOR_MIN * 2 else near[:-1]
            if near and span > FLASH:
                share = span / len(near)
                for i, plate in enumerate(near):
                    wanted = (window_end - t) if i == len(near) - 1 else share
                    hold = cap_hold(plate, wanted)
                    if hold + 1e-6 < FLASH:
                        continue
                    through = _through_unit(spine, t, t + hold, n)
                    emit(plate, n, t - entry["start"], hold, through, True)
                    t = round(t + hold, 3)
        mains = list(main_queue.get(n) or [])
        if not mains:
            continue
        nxt = next((b for b in bearers[idx + 1 :] if b in main_queue or b in pre_queue), None)
        window_end = by_n[nxt]["start"] if nxt else total_end
        span = window_end - t
        while len(mains) > 1 and span / len(mains) < AUTHOR_MIN - 1e-6:
            mains = mains[:1] if span < AUTHOR_MIN * 2 else mains[:-1]
        share = (window_end - t) / len(mains) if mains else 0.0
        for i, plate in enumerate(mains):
            wanted = (window_end - t) if i == len(mains) - 1 else share
            hold = cap_hold(plate, wanted)
            if hold + 1e-6 < FLASH:
                continue
            through = _through_unit(spine, t, t + hold, n)
            emit(plate, n, t - entry["start"], hold, through, False)
            t = round(t + hold, 3)
            if t >= window_end - 1e-3:
                break

    shortages = pack_shots(shots, plate_map, spine, units, pre_rolls)

    out = dict(cut)
    out["shots"] = shots
    out["notes"] = (
        "Each plate plays on the sentence it quotes. A description plate "
        "takes the pickup silence before the next spoken sentence. Published "
        "source figures hold their contiguous addressed span once (P13). "
        "Photographic plates pack inside the hold cap without opening gaps."
    )
    if shortages and fail_on_shortage:
        raise PackingShortageError(shortages, out)
    if shortages:
        out["shortages"] = shortages
    return out


def run_fixture(path: Path) -> int:
    """Audio-free packer test harness for executable rule cases."""
    doc = yaml.safe_load(path.read_text()) or {}
    units = doc["units"]
    plates = {p["id"]: p for p in doc["plates"]}
    cut = dict(doc["cut"])
    lo, hi = cut["unit_range"]
    spoken = {
        n
        for n, u in enumerate(units, 1)
        if lo <= n <= hi and u.get("bucket") in SPOKEN
    }
    pre_rolls, pre_queue, main_queue, old_by_pid = plan_queues(cut, plates, units, spoken)
    # Build synthetic spine from fixture unit durations (no audio files needed).
    t = 0.0
    spine: list[dict] = []
    for n in range(lo, hi + 1):
        if n not in spoken:
            continue
        dur = float(units[n - 1].get("seconds") or 4.0)
        pre = float(pre_rolls.get(n) or 0.0)
        start = round(t, 3)
        audio_start = round(t + pre, 3)
        end = round(audio_start + dur, 3)
        spine.append(
            {
                "n": n,
                "start": start,
                "audio_start": audio_start,
                "end": end,
                "seconds": dur,
                "pre_roll": pre,
                "pad": 0.0,
            }
        )
        t = end
    try:
        seated = seat_cut(
            cut,
            units,
            spine,
            pre_rolls,
            pre_queue,
            main_queue,
            old_by_pid,
            plates=plates,
            fail_on_shortage=True,
        )
    except PackingShortageError as exc:
        print(f"FAIL packer shortage: {exc}")
        print(json.dumps({"shortages": exc.shortages}, indent=2))
        return 1
    print(f"PASS packer fixture ({path.name}): shots={len(seated['shots'])}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cut", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument(
        "--fixture",
        type=Path,
        help="YAML fixture proving gap packing and fail-closed shortages without audio",
    )
    args = ap.parse_args()
    if args.fixture:
        fp = args.fixture if args.fixture.is_absolute() else ROOT / args.fixture
        return run_fixture(fp)
    if not (args.cut and args.out):
        ap.error("--cut and --out are required unless --fixture is given")
    cut_path = args.cut if args.cut.is_absolute() else ROOT / args.cut
    out_path = args.out if args.out.is_absolute() else ROOT / args.out
    cut = yaml.safe_load(cut_path.read_text())
    lo, hi = cut["unit_range"]
    plates_path = ROOT / cut["plates"]
    pkg = yaml.safe_load(plates_path.read_text()) or {}
    plates = {p["id"]: p for p in merged_plates(pkg.get("plates") or [], plates_path)}
    units = yaml.safe_load((ROOT / cut["buckets"]).read_text())["units"]
    tts = yaml.safe_load((ROOT / cut["tts_manifest"]).read_text())
    spoken = {
        n
        for n, u in enumerate(units, 1)
        if lo <= n <= hi and u.get("bucket") in SPOKEN
    }
    tts_by_n = {ln["n"]: ln for ln in tts["lines"] if ln["n"] in spoken}
    pre_rolls, pre_queue, main_queue, old_by_pid = plan_queues(cut, plates, units, spoken)
    for plate in plates.values():
        if plate["id"] in old_by_pid:
            continue
        src = plate.get("source_unit_n")
        if src is None or not (lo <= int(src) <= hi):
            continue
        old_by_pid[plate["id"]] = {}
    extra = [
        {"plate_id": pid}
        for pid in old_by_pid
        if pid not in {sh.get("plate_id") for sh in cut.get("shots") or []}
    ]
    if extra:
        cut = dict(cut)
        cut["shots"] = list(cut.get("shots") or []) + extra
        pre_rolls, pre_queue, main_queue, old_by_pid = plan_queues(
            cut, plates, units, spoken
        )
    from assemble_segment_animatic import ffprobe_duration

    spine = build_spoken_spine(
        units, lo, hi, tts_by_n, pre_rolls, ffprobe_duration, ROOT
    )
    try:
        seated = seat_cut(
            cut,
            units,
            spine,
            pre_rolls,
            pre_queue,
            main_queue,
            old_by_pid,
            plates=plates,
            fail_on_shortage=True,
        )
    except PackingShortageError as exc:
        print(f"FAIL seat_on_words: {exc}", file=sys.stderr)
        print(json.dumps({"shortages": exc.shortages}, indent=2), file=sys.stderr)
        return 1
    seated["package_id"] = out_path.stem
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        yaml.safe_dump(seated, sort_keys=False, allow_unicode=True, width=100)
    )
    print(f"wrote {out_path} shots={len(seated['shots'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
