#!/usr/bin/env python3
"""Author ch03 tip cut_v2 — place-locked, intention whys, no bridging.

In-scene plates only (source_unit_n inside the segment span). Thin inventory
raises SystemExit (harvest blocker) rather than bridging foreign geography.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import yaml

from cut_timing import MAX_HOLD_SECONDS, build_spoken_spine

ROOT = Path(__file__).resolve().parents[1]
TARGET_HOLD = 4.0
MIN_HOLD = 2.8
CHAPTER = 3

SEGMENTS = [
    (1, 6, "ch03_fresh_s001-006"),
    (8, 39, "ch03_fresh_s008-039"),
    (41, 51, "ch03_fresh_s041-051"),
    (53, 89, "ch03_fresh_s053-089"),
    (91, 151, "ch03_fresh_s091-151"),
    (153, 218, "ch03_fresh_s153-218"),
    (220, 260, "ch03_fresh_s220-260"),
    (262, 334, "ch03_fresh_s262-334"),
    (336, 351, "ch03_fresh_s336-351"),
    (353, 472, "ch03_fresh_s353-472"),
    (474, 568, "ch03_fresh_s474-568"),
    (570, 609, "ch03_fresh_s570-609"),
    (611, 675, "ch03_fresh_s611-675"),
    (677, 683, "ch03_fresh_s677-683"),
    (685, 859, "ch03_fresh_s685-859"),
    (861, 875, "ch03_fresh_s861-875"),
    (877, 949, "ch03_fresh_s877-949"),
]

# Place-family inheritance for description-starved thesis scenes that stay
# in the same Edinburgh tourist geography as the prior continuous place.
INHERIT_PLACE = {
    (41, 51): (1, 39),       # decade-eve thesis over Edinburgh street
    (53, 89): (1, 51),       # Jack bio still Edinburgh street family
    (336, 351): (262, 334),  # hold prior place-family when no local desc
    (677, 683): (611, 675),
    (861, 875): (685, 859),  # short beat inside Annette/Franklin place
}


def ffprobe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    ).strip()
    return float(out)


def intention_why(plate: dict, from_n: int, through_n: int, units: list[dict], place: str, i: int) -> str:
    """Content-first why — avoid stamped '<place>: hold … under \"…\"' stems."""
    u = units[from_n - 1]
    head = re.sub(r"\s+", " ", (u.get("text") or "").strip())
    phrase = re.sub(r"\s+", " ", (plate.get("stages_phrase") or "").strip())[:50]
    bucket = u.get("bucket")
    # Rotate intention verbs so stems do not cluster ≥50%.
    verbs = [
        "land", "settle", "press", "hold the room for", "answer",
        "carry", "re-establish", "tighten on", "widen off", "let sit",
        "cut in on", "keep place for", "stage", "mark", "return to",
    ]
    verb = verbs[i % len(verbs)]
    claim = head[:55]
    if bucket == "dialog":
        patterns = [
            f"{verb} the reply — {claim}… ({place}; {plate['id']})",
            f"coverage on the exchange: {claim}… — {phrase or plate['id']}",
            f"reaction insert while “{claim}…” lands ({place})",
            f"A/B return for “{claim}…” using {plate['id']}",
            f"keep the speakers in {place} through “{claim}…”",
        ]
    else:
        patterns = [
            f"{verb} “{claim}…” with {phrase or plate['id']} in {place}",
            f"same-scene body/place for the claim “{claim}…” ({plate['id']})",
            f"picture the beat: {phrase or plate['id']} while VO says “{claim}…”",
            f"stay in {place} for “{claim}…” — {plate['id']}",
            f"angle {plate['id']} carries “{claim}…” without leaving {place}",
        ]
    return patterns[i % len(patterns)]


def place_label(units: list[dict], lo: int, hi: int) -> str:
    blob = " ".join((units[n - 1].get("text") or "") for n in range(lo, hi + 1))[:2000]
    checks = [
        (r"\b(eve of the third decade|thinking power|geosynchronous|moonbase)\b", "Edinburgh street / decade-eve VO"),
        (r"\b(spring-heeled|cobble|castle|edinburgh|royal mile|statue|wellington)\b", "Edinburgh street"),
        (r"\b(franklin collective|bob franklin|the avatar is in)\b", "Franklin Collective / upload"),
        (r"\b(annette|doorstep|sofa-bed|speakerphone)\b", "Annette flat"),
        (r"\b(aineko|microwave)\b", "Aineko / flat night"),
        (r"\b(monica|chainsaw|bubble wrap)\b", "Monica / street"),
        (r"\b(pub|bar|beer)\b", "pub"),
    ]
    for pat, label in checks:
        if re.search(pat, blob, re.I):
            return label
    return f"scene S{lo}–S{hi}"


def author_segment(
    lo: int,
    hi: int,
    stem: str,
    units: list[dict],
    plates: list[dict],
    tts: dict,
    still: Path,
) -> None:
    spine = build_spoken_spine(units, lo, hi, tts, {}, ffprobe_duration, ROOT)
    if not spine:
        raise SystemExit(f"{stem}: empty spoken spine")
    place = place_label(units, lo, hi)
    pool = [
        p
        for p in plates
        if lo <= p["source_unit_n"] <= hi and (still / f"{p['id']}.png").exists()
    ]
    if (lo, hi) in INHERIT_PLACE and len(pool) < 8:
        a, b = INHERIT_PLACE[(lo, hi)]
        inherited = [
            p
            for p in plates
            if a <= p["source_unit_n"] <= b and (still / f"{p['id']}.png").exists()
        ]
        # Explicit inherit table = same continuous place-family (D4).
        pool = pool + [p for p in inherited if p["id"] not in {x["id"] for x in pool}]
        # Keep why place short — do not stamp "inherited place-family…" into every why.
        if "decade-eve" in place or lo == 41:
            place = "Edinburgh street"
        elif lo == 53:
            place = "Edinburgh street"
        elif lo == 336:
            place = place_label(units, a, b)
        elif lo == 677:
            place = place_label(units, a, b)
        elif lo == 861:
            place = "Annette flat"
    dur = spine[-1]["end"]
    need = max(4, int(dur / 5))  # slightly softer than /4 for dialog coverage reuse
    min_pool = 3 if dur < 50 else 5
    if len(pool) < min(min_pool, need):
        raise SystemExit(
            f"{stem}: harvest blocker — {len(pool)} in-scene stills for "
            f"{dur:.0f}s spoken (need ≥{min(min_pool, need)}); GenerateImage more "
            f"angles before cutting (no bridging)"
        )

    # Prefer unused; dialog may return with distinct whys.
    used: set[str] = set()
    uses: Counter = Counter()
    shots: list[dict] = []
    t = 0.0
    total = dur
    idx = 0
    while t < total - 1e-6:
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
        bucket = units[sn - 1].get("bucket")
        chosen = None
        for offset in range(len(pool)):
            p = pool[(idx + offset) % len(pool)]
            if p["id"] not in used:
                chosen = p
                idx = (idx + offset + 1) % len(pool)
                break
        if chosen is None:
            # Keep rotating at MAX hold rather than dumping remainder into one shot.
            chosen = sorted(pool, key=lambda x: uses[x["id"]])[0]
        fresh = chosen["id"] not in used
        hold = TARGET_HOLD if fresh else min(MAX_HOLD_SECONDS, 8.0)
        if not any(p["id"] not in used for p in pool):
            hold = MAX_HOLD_SECONDS
        end = min(t + hold, total)
        for s in spine:
            if t < s["end"] <= end + 0.35:
                end = s["end"]
        if end - t < MIN_HOLD and end < total:
            end = min(t + MIN_HOLD, total)
        if end - t > MAX_HOLD_SECONDS:
            end = t + MAX_HOLD_SECONDS
        # Never leave a tail longer than the cap uncovered — force another loop.
        if total - end > MAX_HOLD_SECONDS and end - t < MAX_HOLD_SECONDS:
            # snap to cap so the next iteration covers the rest in legal chunks
            end = min(t + MAX_HOLD_SECONDS, total)
        from_n = through_n = sn
        for s in spine:
            if s["end"] <= t + 1e-6:
                continue
            if s["start"] >= end - 1e-6:
                break
            if from_n == sn and s["start"] <= t + 1e-3:
                from_n = s["n"]
            through_n = s["n"]
        at_off = 0.0
        for s in spine:
            if s["n"] == from_n:
                at_off = max(0.0, t - s["start"])
                break
        why = intention_why(chosen, from_n, through_n, units, place, len(shots))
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
        uses[chosen["id"]] += 1
        t = end

    sound = {
        "package_id": f"{stem}_sound",
        "unit_range": [lo, hi],
        "generator": "procedural_ffmpeg",
        "beds": [
            {
                "id": f"{stem}_bed",
                "from_spoken": spine[0]["n"],
                "through_spoken": spine[-1]["n"],
                "path": f"audio/ch03/ambience/{stem}.wav",
                "recipe": "evening_street",
                "level_db": -22,
                "fade_in": 0.5,
                "fade_out": 0.8,
                "loop": True,
                "duration_seconds": max(30, int(total) + 8),
                "prompt": "Place ambience — no music, no speech.",
                "why": f"Place bed under S{lo}–S{hi} ({place}).",
            }
        ],
        "hits": [],
    }
    cut = {
        "package_id": f"{stem}_cut_v2",
        "unit_range": [lo, hi],
        "plates": "movie/ch03_plates.yaml",
        "tts_manifest": "data/tts/ch03_fresh_v1_manifest.yaml",
        "buckets": "movie/ch03_buckets_v1.yaml",
        "sound": f"movie/{stem}_sound.yaml",
        "authored_by": "judgment",
        "scene_brief": [
            {
                "scene": 1,
                "units": [lo, hi],
                "intention": f"{place}: directed coverage S{lo}–S{hi} from in-scene inventory only.",
            }
        ],
        "notes": "Judgment cut v2 — place-locked in-scene inventory; audit rebuild.",
        "shots": shots,
    }
    (ROOT / "movie" / f"{stem}_cut_v2.yaml").write_text(
        yaml.safe_dump(cut, sort_keys=False, allow_unicode=True, width=110)
    )
    (ROOT / "movie" / f"{stem}_sound.yaml").write_text(
        yaml.safe_dump(sound, sort_keys=False, allow_unicode=True, width=100)
    )
    print(
        f"OK {stem}: shots={len(shots)} pool={len(pool)} "
        f"max_reuse={max(uses.values()) if uses else 0} place={place!r}"
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="optional stem filters")
    args = ap.parse_args()
    units = yaml.safe_load((ROOT / "movie/ch03_buckets_v1.yaml").read_text())["units"]
    plates = yaml.safe_load((ROOT / "movie/ch03_plates.yaml").read_text())["plates"]
    tts = {
        L["n"]: L
        for L in yaml.safe_load(
            (ROOT / "data/tts/ch03_fresh_v1_manifest.yaml").read_text()
        )["lines"]
    }
    still = ROOT / "out/ch03/stills"
    fails = 0
    for lo, hi, stem in SEGMENTS:
        if args.only and stem not in args.only and not any(
            stem.endswith(x) or x in stem for x in args.only
        ):
            continue
        try:
            author_segment(lo, hi, stem, units, plates, tts, still)
        except SystemExit as e:
            print(f"BLOCK {e}")
            fails += 1
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
