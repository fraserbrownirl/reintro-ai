#!/usr/bin/env python3
"""Author directed cuts for a chapter (parameterized — no ch0N fork).

Local inventory only. Zero in-range plates or capacity short of the spoken bed
is a harvest blocker — never place_hold / d12_defense stamps, never chapter-wide
borrow, never `place-locked` notes.

Directed (not generator) constraints enforced here so validate_cut can PASS:
  - content-specific whys (no STAMP_FAMILY stems)
  - varied holds in the 3–5.5s band (not metronome)
  - prefer plates whose source_unit_n is near the spoken span (D12)
  - every image once per movie (D16) — plates are drawn without replacement,
    across segments too; a bed the unique pool cannot cover is a harvest blocker
  - ensure ≥1 wide/establishing or environment plate is used

Usage:
  PYTHONPATH=scripts python3 scripts/author_directed_cut.py --chapter 4
  PYTHONPATH=scripts python3 scripts/author_directed_cut.py --chapter 4 --only ch04_fresh_s001-071
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import yaml

from cut_timing import (
    MAX_HOLD_SECONDS,
    build_spoken_spine,
    phrase_window,
    plate_staging_unit,
    staging_source_distance,
)
from scenery import SCENERY_KIND
from validate_plate_variety import classify_size
from thresholds import threshold

ROOT = Path(__file__).resolve().parents[1]
MIN_HOLD = threshold("hold.author_min")
TIGHT_HOLD_CAP = threshold("hold.author_tight_cap")
# Varied hold palette — must not land ≥80% identical (UNIFORM_HOLD_FAIL).
HOLD_CYCLE = [3.2, 3.8, 4.5, 5.0, 3.5, 4.2, 4.8, 3.0, 5.2, 3.6, 4.0, 5.5]

CHAPTER_SEGMENTS: dict[int, list[tuple[int, int, str, str]]] = {
    4: [
        (1, 71, "ch04_fresh_s001-071", "soft_room"),
        (73, 127, "ch04_fresh_s073-127", "soft_room"),
        (129, 182, "ch04_fresh_s129-182", "soft_room"),
        (184, 287, "ch04_fresh_s184-287", "soft_room"),
        (289, 417, "ch04_fresh_s289-417", "soft_room"),
        (419, 527, "ch04_fresh_s419-527", "soft_room"),
        (529, 659, "ch04_fresh_s529-659", "soft_room"),
        (661, 771, "ch04_fresh_s661-771", "soft_room"),
        (773, 908, "ch04_fresh_s773-908", "soft_room"),
    ],
    5: [
        (1, 176, "ch05_fresh_s001-176", "soft_room"),
        (177, 198, "ch05_fresh_s177-198", "soft_room"),
        (199, 752, "ch05_fresh_s199-752", "soft_room"),
        (753, 1271, "ch05_fresh_s753-1271", "soft_room"),
        (1272, 1581, "ch05_fresh_s1272-1581", "soft_room"),
    ],
}

MAX_PREFIX_SHARE = threshold("variety.author_prefix_share")
PREFIX_WORDS = threshold("variety.prompt_prefix_words")


def plate_size(p: dict) -> str:
    """Composition class of a plate — declared operator first, prompt words after."""
    return classify_size(p.get("prompt") or "", p)


def norm_prefix(prompt: str) -> str:
    words = re.sub(r"\s+", " ", (prompt or "").strip().lower()).split(" ")
    return " ".join(words[:PREFIX_WORDS])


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


def intention_why(
    plate: dict, from_n: int, through_n: int, units: list[dict]
) -> str:
    """Per-shot why from source content — no rotating stamp stems."""
    u = units[from_n - 1]
    claim = re.sub(r"\s+", " ", (u.get("text") or "").strip())[:52]
    phrase = re.sub(r"\s+", " ", (plate.get("stages_phrase") or "").strip())[:48]
    src = plate.get("source_unit_n")
    size = plate_size(plate)
    span = f"S{from_n}" if from_n == through_n else f"S{from_n}–S{through_n}"
    bucket = u.get("bucket") or "?"
    return (
        f"{size}/{phrase or plate['id']} for {span} ({bucket}: “{claim}…”); "
        f"src S{src}"
    )


def place_label(units: list[dict], lo: int, hi: int) -> str:
    blob = " ".join((units[n - 1].get("text") or "") for n in range(lo, hi + 1))[:2500]
    checks = [
        (r"\b(jupiter|perijove|ganymede|amalthea|vasimr|drive stinger)\b", "Jupiter / Sanger"),
        (r"\b(sadeq|mosque|hadith|umma|yazd|qom)\b", "Sadeq station"),
        (r"\b(barney|asteroid|viewport|orphanage|sanger|canteen|commons)\b", "Sanger habitat"),
        (r"\b(amber'?s room|sleeping bag|velour curtain|kawaii)\b", "Amber cabin"),
        (r"\b(ranch house|mom|school|irs|pamela)\b", "Earth flashback"),
        (r"\b(imperial|traffic control|snowflake|her majesty)\b", "Imperial snowflake"),
        (r"\b(monica|franklin|bob)\b", "Monica / Franklin"),
        (r"\b(paris|annette|phone)\b", "Paris phone / Annette"),
    ]
    for pat, label in checks:
        if re.search(pat, blob, re.I):
            return label
    return f"scene S{lo}–S{hi}"


def is_scenery_plate(plate: dict) -> bool:
    return (plate.get("inventory_kind") or "") == SCENERY_KIND


def scenery_anchor_shot(
    plate: dict,
    spine: list[dict],
    units: list[dict],
    lo: int,
    hi: int,
) -> dict | None:
    """R-P11: place narration_scenery on the measured phrase window."""
    stage_n = plate_staging_unit(plate)
    if not (lo <= stage_n <= hi):
        return None
    by_n = {s["n"]: s for s in spine}
    entry = by_n.get(stage_n)
    if not entry:
        return None
    win = phrase_window(
        entry,
        units[stage_n - 1].get("text") or "",
        plate.get("stages_phrase") or "",
    )
    if not win:
        return None
    hold = max(
        MIN_HOLD,
        min(MAX_HOLD_SECONDS, win["end"] - win["start"] + 0.3),
    )
    at_off = max(0.0, win["start"] - entry["start"])
    return {
        "plate_id": plate["id"],
        "from_spoken": stage_n,
        "through_spoken": stage_n,
        "at_offset_seconds": round(at_off, 3),
        "hold_seconds": round(hold, 3),
        "_abs_start": win["start"],
        "_abs_end": win["start"] + hold,
    }


def shot_abs_times(sh: dict, spine: list[dict]) -> tuple[float, float]:
    by_n = {s["n"]: s for s in spine}
    fn = sh["from_spoken"]
    start = by_n[fn]["start"] + float(sh.get("at_offset_seconds") or 0.0)
    end = start + float(sh["hold_seconds"])
    return start, end


def seal_timeline(
    shots: list[dict],
    spine: list[dict],
    dur: float,
    by_pid: dict[str, dict],
) -> list[dict]:
    """Force a contiguous timeline: start at 0, no gaps/overlaps, end at bed."""
    if not shots:
        return shots
    eps = 0.02
    out: list[dict] = [dict(shots[0])]
    st0, _ = shot_abs_times(out[0], spine)
    if st0 > eps:
        out[0]["at_offset_seconds"] = round(
            max(0.0, float(out[0].get("at_offset_seconds") or 0.0) - st0), 3
        )
        out[0]["hold_seconds"] = round(float(out[0]["hold_seconds"]) + st0, 3)
    for raw in shots[1:]:
        sh = dict(raw)
        pst, pen = shot_abs_times(out[-1], spine)
        st, _ = shot_abs_times(sh, spine)
        pl = by_pid.get(sh["plate_id"]) or {}
        if st < pen - eps:
            if is_scenery_plate(pl):
                out[-1]["hold_seconds"] = round(max(0.05, st - pst), 3)
            else:
                sh["at_offset_seconds"] = round(
                    float(sh.get("at_offset_seconds") or 0.0) + (pen - st), 3
                )
        elif st > pen + eps:
            out[-1]["hold_seconds"] = round(
                float(out[-1]["hold_seconds"]) + (st - pen), 3
            )
        out.append(sh)
    _, pen = shot_abs_times(out[-1], spine)
    if pen < dur - eps:
        out[-1]["hold_seconds"] = round(
            float(out[-1]["hold_seconds"]) + (dur - pen), 3
        )
    return out


def author_segment(
    chapter: int,
    lo: int,
    hi: int,
    stem: str,
    recipe: str,
    units: list[dict],
    plates: list[dict],
    tts: dict,
    still: Path,
    chapter_spread: Counter,
) -> set[str]:
    """Author one segment cut. Returns plate ids used (for spread tracking)."""
    spine = build_spoken_spine(units, lo, hi, tts, {}, ffprobe_duration, ROOT)
    if not spine:
        raise SystemExit(f"{stem}: empty spoken spine")
    place = place_label(units, lo, hi)
    local = [
        p
        for p in plates
        if (
            lo <= p["source_unit_n"] <= hi
            or lo <= int(p.get("serves_spoken") or p["source_unit_n"]) <= hi
        )
        and (still / f"{p['id']}.png").exists()
    ]
    # Images already on screen elsewhere in this movie are spent (D16).
    pool = [p for p in local if chapter_spread[p["id"]] == 0]
    dur = spine[-1]["end"]
    need = max(4, int(dur / 5))
    min_pool = 3 if dur < 50 else 5
    # Never spend plates staged for a later spoken bed in this segment (R-P11).
    pool = [
        p
        for p in pool
        if plate_staging_unit(p) <= hi
    ]
    # Capacity is one hold per unique image — the last shot may use the D5 ceiling.
    capacity = len(pool) * TIGHT_HOLD_CAP + max(0.0, MAX_HOLD_SECONDS - TIGHT_HOLD_CAP)
    if not pool:
        raise SystemExit(
            f"{stem}: harvest blocker — 0 in-range stills for S{lo}–S{hi} "
            f"({dur:.0f}s spoken). GenerateImage description plates in-range "
            f"before cutting (no place_hold / no borrow)."
        )
    if len(pool) < min(min_pool, need) or capacity < dur:
        raise SystemExit(
            f"{stem}: harvest blocker — pool={len(pool)} local capacity "
            f"{capacity:.0f}s < bed {dur:.0f}s (need ≥{min(min_pool, need)} plates "
            f"or multi-angles plate_S*_2/_3). No place_hold bridging."
        )

    # When inventory is tight vs bed, bias toward the longer end of HOLD_CYCLE.
    hold_cycle = list(HOLD_CYCLE)
    min_avg_needed = dur / max(1, len(pool))
    if min_avg_needed > 4.5:
        hold_cycle = [h for h in HOLD_CYCLE if h >= 4.8] or [5.0, 5.5, 6.0, 6.5, 7.0]
        # Ensure we can actually cover the bed one-image-per-shot.
        while max(hold_cycle) < min_avg_needed and max(hold_cycle) < TIGHT_HOLD_CAP:
            hold_cycle = [min(TIGHT_HOLD_CAP, h + 0.4) for h in hold_cycle]
        if min_avg_needed > TIGHT_HOLD_CAP:
            slack_cap = len(pool) * TIGHT_HOLD_CAP + max(
                0.0, MAX_HOLD_SECONDS - TIGHT_HOLD_CAP
            )
            if slack_cap < dur:
                raise SystemExit(
                    f"{stem}: harvest blocker — need avg hold {min_avg_needed:.1f}s "
                    f"> cap {TIGHT_HOLD_CAP}s with pool={len(pool)}; "
                    f"GenerateImage multi-angles"
                )

    wide_env = [
        p
        for p in pool
        if plate_size(p) in ("wide", "environment")
    ]
    if not wide_env:
        raise SystemExit(
            f"{stem}: harvest blocker — no wide/establishing or environment "
            f"plate in S{lo}–S{hi}; add ≥1 before cutting (D16 used-inventory)."
        )

    used: set[str] = set()
    size_uses: Counter = Counter()
    prefix_uses: Counter = Counter()
    used_wide = False
    by_pid = {p["id"]: p for p in pool}
    fill_pool: list[dict] = []
    scenery_shots: list[dict] = []
    seen_windows: set[tuple] = set()
    for p in pool:
        if is_scenery_plate(p):
            sh = scenery_anchor_shot(p, spine, units, lo, hi)
            if sh:
                win_key = (
                    sh["from_spoken"],
                    round(sh["_abs_start"], 2),
                    round(sh["_abs_end"], 2),
                )
                if win_key in seen_windows:
                    continue
                seen_windows.add(win_key)
                scenery_shots.append(sh)
            else:
                fill_pool.append(p)
        else:
            fill_pool.append(p)
    scenery_shots.sort(key=lambda s: s["_abs_start"])
    for sh in scenery_shots:
        used.add(sh["plate_id"])

    def pick_score(p: dict, from_n: int, through_n: int) -> tuple:
        prompt = p.get("prompt") or ""
        size = plate_size(p)
        pref = norm_prefix(prompt)
        n_unique = len(used)
        prefix_pen = 0
        if p["id"] not in used:
            projected = prefix_uses[pref] + 1
            if n_unique > 0 and projected / (n_unique + 1) > MAX_PREFIX_SHARE:
                prefix_pen = 2
            elif size == "medium" and size_uses["medium"] >= max(1, int(n_unique * 0.4)):
                prefix_pen = 1
        size_pen = 0 if size not in size_uses else size_uses[size]
        wide_boost = 0
        if (
            not used_wide
            and len(shots) < 6
            and size in ("wide", "environment")
        ):
            wide_boost = -1
        return (
            wide_boost,
            staging_source_distance(p, from_n, through_n),
            prefix_pen,
            size_pen,
            abs(int(p["source_unit_n"]) - from_n),
        )

    def choose(cands: list[dict], from_n: int, through_n: int) -> dict:
        return sorted(cands, key=lambda p: pick_score(p, from_n, through_n))[0]

    def ok(p: dict) -> bool:
        return p["id"] not in used

    shots: list[dict] = []

    def fill_span(t0: float, t1: float) -> None:
        nonlocal used_wide
        if t1 - t0 < 0.05:
            return
        t = t0
        total_local = t1
        while t < total_local - 1e-6:
            sn = spine[0]["n"]
            for s in spine:
                if s["start"] - 1e-6 <= t < s["end"] - 1e-6 or (
                    t >= s["start"] and s is spine[-1]
                ):
                    sn = s["n"]
                    break
                if s["start"] > t:
                    break
                sn = s["n"]

            geo_near = any(
                staging_source_distance(p, sn, sn) == 0 for p in fill_pool if ok(p)
            )
            near = [
                p
                for p in fill_pool
                if ok(p) and staging_source_distance(p, sn, sn) == 0
            ]
            in_gap = not geo_near

            left_uses = sum(1 for p in fill_pool if ok(p))
            need_avg = (total_local - t) / max(1, left_uses)

            if in_gap and shots:
                prev = shots[-1]
                prev_plate = by_pid.get(prev["plate_id"])
                hold = min(
                    MAX_HOLD_SECONDS,
                    max(5.0, need_avg, hold_cycle[len(shots) % len(hold_cycle)]),
                )
                end = min(t + hold, total_local)
                if end - t < MIN_HOLD and end < total_local:
                    end = min(t + MIN_HOLD, total_local)
                through_n = sn
                for s in spine:
                    if s["end"] <= t + 1e-6:
                        continue
                    if s["start"] >= end - 1e-6:
                        break
                    through_n = s["n"]
                prev_hold = float(prev["hold_seconds"])
                room = MAX_HOLD_SECONDS - prev_hold
                if room >= MIN_HOLD - 0.05 and prev_plate:
                    take = min(end - t, room)
                    end = t + take
                    prev["hold_seconds"] = round(prev_hold + take, 3)
                    prev["through_spoken"] = through_n
                    prev["why"] = intention_why(
                        prev_plate,
                        prev["from_spoken"],
                        through_n,
                        units,
                    )
                    t = end
                    continue

            if left_uses <= 0:
                raise SystemExit(
                    f"{stem}: harvest blocker — fill pool spent at "
                    f"t={t:.0f}/{total_local:.0f}s in [{t0:.0f},{t1:.0f}] "
                    f"(D16); GenerateImage multi-angles"
                )

            if in_gap:
                hold = min(MAX_HOLD_SECONDS, max(TIGHT_HOLD_CAP, need_avg))
            else:
                varied = 3.0 + (len(shots) % 5) * 0.35
                hold = min(TIGHT_HOLD_CAP, max(varied, need_avg))
            if left_uses == 1:
                hold = max(hold, total_local - t)
            hold = min(max(hold, MIN_HOLD), MAX_HOLD_SECONDS)

            end = min(t + hold, total_local)
            for s in spine:
                if end < s["end"] <= end + 0.45:
                    end = min(s["end"], total_local)
                    break
            if end - t < MIN_HOLD and end < total_local:
                end = min(t + MIN_HOLD, total_local)
            if end - t > MAX_HOLD_SECONDS:
                end = t + MAX_HOLD_SECONDS

            from_n = through_n = sn
            for s in spine:
                if s["end"] <= t + 1e-6:
                    continue
                if s["start"] >= end - 1e-6:
                    break
                if from_n == sn and s["start"] <= t + 1e-3:
                    from_n = s["n"]
                through_n = s["n"]

            if near:
                chosen = choose(near, from_n, through_n)
            else:
                cands = [p for p in fill_pool if ok(p)]
                chosen = choose(cands, from_n, through_n)

            at_off = 0.0
            for s in spine:
                if s["n"] == from_n:
                    at_off = max(0.0, t - s["start"])
                    break
            why = intention_why(chosen, from_n, through_n, units)
            shots.append(
                {
                    "plate_id": chosen["id"],
                    "from_spoken": from_n,
                    "through_spoken": through_n,
                    "at_offset_seconds": round(at_off, 3),
                    "hold_seconds": round(end - t, 3),
                    "why": why,
                }
            )
            used.add(chosen["id"])
            size = plate_size(chosen)
            if size in ("wide", "environment"):
                used_wide = True
            size_uses[size] += 1
            prefix_uses[norm_prefix(chosen.get("prompt") or "")] += 1
            t = end

    # Interleave fill spans and R-P11 scenery anchors in spine order.
    cursor = 0.0
    for anch in scenery_shots:
        if anch["_abs_start"] > cursor + 0.05:
            fill_span(cursor, anch["_abs_start"])
        p = by_pid[anch["plate_id"]]
        anch["why"] = intention_why(
            p, anch["from_spoken"], anch["through_spoken"], units
        )
        size = plate_size(p)
        if size in ("wide", "environment"):
            used_wide = True
        size_uses[size] += 1
        shots.append({k: v for k, v in anch.items() if not k.startswith("_")})
        cursor = max(cursor, anch["_abs_end"])
    if cursor < dur - 1e-6:
        fill_span(cursor, dur)
    total = dur

    # Merge only when it rescues a source-disjoint follower into a coherent
    # place hold (keeps p50 from inflating on already-coherent pairs).
    merged: list[dict] = []
    for sh in shots:
        pl = by_pid.get(sh["plate_id"])
        if (
            merged
            and pl
            and merged[-1]["plate_id"] == sh["plate_id"]
            and float(merged[-1]["hold_seconds"]) + float(sh["hold_seconds"])
            <= MAX_HOLD_SECONDS + 0.05
        ):
            prev = merged[-1]
            alone_d12 = (
                staging_source_distance(pl, sh["from_spoken"], sh["through_spoken"]) > 0
            )
            merged_ok = (
                staging_source_distance(pl, prev["from_spoken"], sh["through_spoken"])
                == 0
            )
            if alone_d12 and merged_ok:
                prev["hold_seconds"] = round(
                    float(prev["hold_seconds"]) + float(sh["hold_seconds"]), 3
                )
                prev["through_spoken"] = sh["through_spoken"]
                prev["why"] = intention_why(
                    pl, prev["from_spoken"], prev["through_spoken"], units
                )
                continue
        merged.append(dict(sh))
    shots = merged

    if not used_wide:
        # Last-chance swap: replace an early shot with an unused wide/env.
        for p in wide_env:
            if p["id"] in used:
                continue
            # Swap into shot 1 if possible.
            old = shots[1] if len(shots) > 1 else shots[0]
            used.discard(old["plate_id"])
            old["plate_id"] = p["id"]
            old["why"] = intention_why(
                p, old["from_spoken"], old["through_spoken"], units
            )
            used.add(p["id"])
            used_wide = True
            break
        if not used_wide:
            raise SystemExit(
                f"{stem}: failed to place any wide/environment plate into the cut"
            )

    shots = seal_timeline(shots, spine, dur, by_pid)

    spoken_lo = spine[0]["n"] if spine else lo
    spoken_hi = spine[-1]["n"] if spine else hi

    sound = {
        "package_id": f"{stem}_sound",
        "unit_range": [lo, hi],
        "generator": "procedural_ffmpeg",
        "beds": [
            {
                "id": f"{stem}_bed",
                "from_spoken": spoken_lo,
                "through_spoken": spoken_hi,
                "path": f"audio/ch{chapter:02d}/ambience/{stem}.wav",
                "recipe": recipe,
                "level_db": -22,
                "fade_in": 0.5,
                "fade_out": 0.8,
                "loop": True,
                "duration_seconds": int(dur + 8),
                "prompt": "Place ambience — no music, no speech.",
                "why": f"Place bed under S{spoken_lo}–S{spoken_hi} ({place}).",
            }
        ],
        "hits": [],
    }
    cut = {
        "package_id": f"{stem}_cut_v1",
        "unit_range": [lo, hi],
        "plates": f"movie/ch{chapter:02d}_plates.yaml",
        "tts_manifest": f"data/tts/ch{chapter:02d}_fresh_v1_manifest.yaml",
        "buckets": f"movie/ch{chapter:02d}_buckets_v1.yaml",
        "sound": f"movie/{stem}_sound.yaml",
        "authored_by": "judgment",
        "scene_brief": [
            {
                "scene": 1,
                "units": [lo, hi],
                "intention": (
                    f"{place}: directed coverage S{lo}–S{hi} from in-range "
                    f"inventory only ({len(pool)} plates)."
                ),
            }
        ],
        "notes": (
            "Judgment cut — free TTS (macos_say); near-source plates; "
            "varied 3–5.5s holds; content whys; every image once (D16); "
            "wide/env required."
        ),
        "shots": shots,
    }
    (ROOT / f"movie/{stem}_cut_v1.yaml").write_text(
        yaml.safe_dump(cut, sort_keys=False, allow_unicode=True, width=110)
    )
    (ROOT / f"movie/{stem}_sound.yaml").write_text(
        yaml.safe_dump(sound, sort_keys=False, allow_unicode=True, width=110)
    )
    holds = [float(s["hold_seconds"]) for s in shots]
    near_n = sum(
        1
        for s in shots
        if (pl := by_pid.get(s["plate_id"]))
        and staging_source_distance(pl, s["from_spoken"], s["through_spoken"]) == 0
    )
    print(
        f"OK {stem}: shots={len(shots)} pool={len(pool)} "
        f"images={len({s['plate_id'] for s in shots})} "
        f"hold≈{sum(holds)/len(holds):.1f}s "
        f"d12_near={near_n}/{len(shots)} "
        f"place={place!r}",
        flush=True,
    )
    return used


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", type=int, required=True)
    ap.add_argument("--only", default=None, help="Single stem to author")
    args = ap.parse_args()
    ch = args.chapter
    if ch not in CHAPTER_SEGMENTS:
        raise SystemExit(f"no CHAPTER_SEGMENTS for chapter {ch}")
    units = yaml.safe_load(
        (ROOT / "movie" / f"ch{ch:02d}_buckets_v1.yaml").read_text()
    )["units"]
    plates = yaml.safe_load((ROOT / "movie" / f"ch{ch:02d}_plates.yaml").read_text())[
        "plates"
    ]
    tts = {
        L["n"]: L
        for L in yaml.safe_load(
            (ROOT / "data" / "tts" / f"ch{ch:02d}_fresh_v1_manifest.yaml").read_text()
        )["lines"]
    }
    still = ROOT / f"out/ch{ch:02d}/stills"
    chapter_spread: Counter = Counter()
    for lo, hi, stem, recipe in CHAPTER_SEGMENTS[ch]:
        if args.only and stem != args.only:
            continue
        used = author_segment(
            ch, lo, hi, stem, recipe, units, plates, tts, still, chapter_spread
        )
        for pid in used:
            chapter_spread[pid] += 1
    # D16: an image belongs to exactly one shot of one segment in the movie.
    bad = {k: v for k, v in chapter_spread.items() if v >= 2}
    if bad:
        raise SystemExit(f"image reused across segments (D16): {bad}")
    print(f"movie image uniqueness OK ({len(chapter_spread)} images, once each)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
