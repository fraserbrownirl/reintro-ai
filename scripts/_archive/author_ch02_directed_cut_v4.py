#!/usr/bin/env python3
"""Author ch02 tip cut v4 — place-locked, intention whys, legal harvest only.

Rejects the v3 chronological inventory dump:
  - only plates whose *live* bucket source is description (or marked
    supplemental_spectacle)
  - plates stay inside the current scene's unit span (place lock)
  - why names place + intention — never chronological / forward-only
  - figurative narration holds place plates (D17) — never selects a plate
    harvested from that figurative line

Writes movie/ch02_fresh_*_cut_v4.yaml and updates movie/ch02_master.yaml.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

import yaml

from cut_timing import MAX_HOLD_SECONDS, build_spoken_spine
from validate_plate_provenance import check_plates

ROOT = Path(__file__).resolve().parents[1]
TARGET_HOLD = 4.0
MIN_HOLD = 2.8
CHAPTER = 2

# Prefer concrete place / body staging over quote-caption description.
PLACE_SCORE = re.compile(
    r"\b(airport|luton|customs|arrival|hall|baggage|suitcase|luggage|"
    r"hotel|bedroom|window|suite|train|tgv|tunnel|clinic|termini|rome|"
    r"street|bar|cafe|tram|platform|carriage|buffet|shadow|monster|"
    r"chrome|ductwork|counter|reclaim)\b",
    re.I,
)
WEAK_STAGE = re.compile(
    r"^(hello|shut up|ping |and it'?s true|but that'?s okay|he (asks|sighs|mumbles|frowns))",
    re.I,
)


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


def scene_spans(units: list[dict], lo: int, hi: int) -> list[tuple[int, int, str]]:
    """Return [(start, end, place_label)] covering [lo, hi] split on * * *."""
    breaks = [
        n
        for n, u in enumerate(units, 1)
        if lo <= n <= hi and "* * *" in (u.get("text") or "")
    ]
    bounds = [lo]
    for b in breaks:
        if b > lo:
            bounds.append(b)
    bounds.append(hi + 1)
    spans: list[tuple[int, int, str]] = []
    for i in range(len(bounds) - 1):
        a, b = bounds[i], bounds[i + 1] - 1
        if b < a:
            continue
        # skip pure break-only spans
        label = place_label(units, a, b)
        spans.append((a, b, label))
    return spans


def place_label(units: list[dict], a: int, b: int) -> str:
    blob = " ".join((units[n - 1].get("text") or "") for n in range(a, b + 1))
    # Prefer diegetic place cues; avoid false hits (antenatal-clinic, etc.).
    checks = [
        (r"\b(luton|airport|customs|baggage reclaim|arrival hall)\b", "Luton airport"),
        (r"\b(milton keynes|concrete cows)\b", "Milton Keynes hotel"),
        (r"\b(channel tunnel|tgv|buffet car|eurostar)\b", "train / Channel Tunnel"),
        (r"\b(stazione termini|rome\b.*termini|termini into)\b", "Rome Termini"),
        (r"\b(shop floor|ornithopter|wire service)\b", "trade-show floor"),
        (r"\b(de wildemann|embassy)\b", "party"),
        (r"\b(in his shadow, his monster)\b", "opening — monster shadow"),
        (r"\b(news from around the world|second decade of the twenty-first)\b", "news-montage (no place)"),
    ]
    for pat, label in checks:
        if re.search(pat, blob, re.I):
            return label
    return f"scene S{a}–S{b}"


def foreign_twin_ids(plates: list[dict]) -> set[str]:
    """Plate ids whose bytes match another chapter's same-id file (class 27)."""
    errs, _ = check_plates(plates, CHAPTER, only_ids=None)
    bad: set[str] = set()
    for e in errs:
        if "bytes identical to foreign-chapter" in e:
            bad.add(e.split(":", 1)[0].strip())
    return bad


def legal_plates(
    plates: list[dict],
    units: list[dict],
    scene_lo: int,
    scene_hi: int,
    *,
    banned_ids: set[str] | None = None,
) -> list[dict]:
    out: list[dict] = []
    banned_ids = banned_ids or set()
    for p in plates:
        if p["id"] in banned_ids:
            continue
        src = int(p["source_unit_n"])
        if not (scene_lo <= src <= scene_hi):
            continue
        kind = p.get("inventory_kind") or ""
        ub = units[src - 1].get("bucket")
        if ub != "description" and kind != "supplemental_spectacle":
            continue
        still = ROOT / p["still_path"]
        if not still.is_file():
            continue
        # Drop scene-break / empty staging
        phrase = (p.get("stages_phrase") or "").strip()
        if phrase in {"* * *", "*", ""}:
            continue
        out.append(p)
    # Prefer place-rich staging; deprioritize caption-like lines
    def score(p: dict) -> tuple:
        phrase = p.get("stages_phrase") or ""
        place = 1 if PLACE_SCORE.search(phrase) or PLACE_SCORE.search(p.get("description_text") or "") else 0
        weak = 1 if WEAK_STAGE.search(phrase) else 0
        return (-place, weak, int(p["source_unit_n"]), p["id"])

    out.sort(key=score)
    return out


def intention_why(place: str, plate: dict, spoken_n: int) -> str:
    phrase = re.sub(r"\s+", " ", (plate.get("stages_phrase") or "").strip())
    phrase = phrase[:72].rstrip(" ,;:")
    return f"{place}: hold {phrase} under S{spoken_n}"


def author_segment(
    *,
    cut_template: dict,
    units: list[dict],
    plates_pkg: dict,
    lo: int,
    hi: int,
    tts_by_n: dict,
    banned_ids: set[str],
) -> dict:
    plates = plates_pkg["plates"]
    spoken_ns = {
        n
        for n, u in enumerate(units, 1)
        if lo <= n <= hi and u["bucket"] in ("narration", "dialog")
    }
    tts = {n: ln for n, ln in tts_by_n.items() if n in spoken_ns}
    spine = build_spoken_spine(units, lo, hi, tts, {}, ffprobe_duration, ROOT)
    if not spine:
        raise SystemExit(f"no spoken spine for S{lo}–S{hi}")

    spans = scene_spans(units, lo, hi)
    # Map spoken n → place + plate pool for its scene. Narration-only montages
    # inherit the prior scene's place pool (D4 hold) rather than inventing
    # metaphor scenery — harvest debt noted in why.
    scene_for_n: dict[int, tuple[str, list[dict], str]] = {}
    prev_pool: list[dict] = []
    prev_label = ""
    briefs = []
    for a, b, label in spans:
        pool = legal_plates(plates, units, a, b, banned_ids=banned_ids)
        inherit = ""
        if not pool and prev_pool:
            pool = prev_pool
            inherit = prev_label
            label = f"{prev_label} (held through {label})"
        for n in range(a, b + 1):
            scene_for_n[n] = (label, pool, inherit)
        briefs.append(
            {
                "scene": f"S{a}-S{b}",
                "units": [a, b],
                "intention": (
                    f"Stay inside {label}; change angle on place beats only — "
                    f"never literalize figurative VO (D17). "
                    f"{len(pool)} legal plates"
                    + (f" (inherited from {inherit})" if inherit else " in-span")
                    + "."
                ),
            }
        )
        if pool and not inherit:
            prev_pool = pool
            prev_label = label.split(" (held")[0]

    shots: list[dict] = []
    used: set[str] = set()
    t = 0.0
    total = spine[-1]["end"]
    pool_cursors: dict[str, int] = {}

    def plate_at(spoken_n: int) -> tuple[str, dict, str]:
        label, pool, inherit = scene_for_n.get(spoken_n, ("scene", [], ""))
        if not pool:
            raise SystemExit(
                f"S{spoken_n}: no legal in-scene description plates for "
                f"{label} — harvest place plates before cutting"
            )
        # pick next unused, else allow one soft reuse of last place plate with new why
        cur = pool_cursors.get(label, 0)
        for _ in range(len(pool)):
            p = pool[cur % len(pool)]
            cur += 1
            if p["id"] not in used:
                pool_cursors[label] = cur
                return label, p, inherit
        # inventory exhausted — signal reuse; caller lengthens hold instead of thrash
        pool_cursors[label] = cur
        return label, pool[(cur - 1) % len(pool)], inherit

    # Walk spine; prefer fresh plates at ~TARGET_HOLD; if only reuse left, hold
    # up to MAX_HOLD rather than adjacent 4s thrash (D16).
    idx = 0
    while t < total - 1e-6:
        # spoken unit at time t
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

        label, plate, inherit = plate_at(sn)
        fresh = plate["id"] not in used
        hold = TARGET_HOLD if fresh else min(MAX_HOLD_SECONDS, 8.0)
        end = min(t + hold, total)
        # snap end to a spoken boundary when close
        for s in spine:
            if t < s["end"] <= end + 0.35:
                end = s["end"]
        if end - t < MIN_HOLD and end < total:
            end = min(t + MIN_HOLD, total)
        if end - t > MAX_HOLD_SECONDS:
            end = t + MAX_HOLD_SECONDS

        # from_spoken / through_spoken from overlapping spine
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

        why = intention_why(label, plate, from_n)
        if inherit:
            why = (
                f"{label}: hold prior place under montage VO (no in-scene "
                f"description inventory) — {why.split(': ', 1)[-1]}"
            )
        shot = {
            "plate_id": plate["id"],
            "from_spoken": from_n,
            "through_spoken": through_n,
            "at_offset_seconds": round(at_off, 3),
            "hold_seconds": round(end - t, 3),
            "why": why,
        }
        shots.append(shot)
        used.add(plate["id"])
        t = end
        idx += 1
        if idx > 500:
            raise SystemExit("shot runaway")

    # Ensure last shot ends at bed
    # resolve_shots will validate; adjust final hold if needed via hold_seconds
    cut = {
        "package_id": cut_template.get("package_id", "").replace("_v3", "_v4")
        or f"ch02_fresh_s{lo:03d}-{hi:03d}_cut_v4",
        "unit_range": [lo, hi],
        "plates": cut_template["plates"],
        "tts_manifest": cut_template["tts_manifest"],
        "buckets": cut_template["buckets"],
        "sound": cut_template.get("sound"),
        "scene_brief": briefs,
        "notes": (
            "Directed v4: place-locked description plates only; intention whys; "
            "D17 figurative VO holds place — not chronological inventory."
        ),
        "shots": shots,
    }
    return cut


def purge_illegal_plates(plates_pkg: dict, units: list[dict]) -> list[str]:
    """Drop plates whose live source bucket is not description (unless supplemental)."""
    kept = []
    purged = []
    for p in plates_pkg["plates"]:
        src = int(p["source_unit_n"])
        kind = p.get("inventory_kind") or ""
        ub = units[src - 1].get("bucket")
        if ub != "description" and kind != "supplemental_spectacle":
            purged.append(p["id"])
            continue
        phrase = (p.get("stages_phrase") or "").strip()
        if phrase in {"* * *", "*"}:
            purged.append(p["id"])
            continue
        kept.append(p)
    plates_pkg["plates"] = kept
    plates_pkg["plate_count"] = len(kept)
    excl = list(plates_pkg.get("excluded_units") or [])
    for pid in purged:
        try:
            n = int(pid.split("_")[1][1:])
        except (IndexError, ValueError):
            continue
        excl.append(
            {
                "n": n,
                "id": units[n - 1]["id"],
                "reason": (
                    f"purged {pid}: live bucket {units[n-1]['bucket']!r} "
                    f"or non-stageable phrase (D17 / R-P10)"
                ),
            }
        )
    # dedupe exclusions by n+reason tail
    seen = set()
    out_excl = []
    for e in excl:
        key = (e.get("n"), e.get("reason"))
        if key in seen:
            continue
        seen.add(key)
        out_excl.append(e)
    plates_pkg["excluded_units"] = out_excl
    plates_pkg["notes"] = (
        (plates_pkg.get("notes") or "")
        + f" | v4 purge removed {len(purged)} illegal/non-stageable plates."
    ).strip(" |")
    return purged


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--master", type=Path, default=ROOT / "movie/ch02_master.yaml")
    ap.add_argument(
        "--plates", type=Path, default=ROOT / "movie/ch02_plates_auto.yaml"
    )
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    master = yaml.safe_load((ROOT / args.master).read_text())
    plates_pkg = yaml.safe_load((ROOT / args.plates).read_text())
    # buckets from first segment
    first_cut = yaml.safe_load((ROOT / master["segments"][0]["cut"]).read_text())
    units = yaml.safe_load((ROOT / first_cut["buckets"]).read_text())["units"]
    tts = yaml.safe_load((ROOT / first_cut["tts_manifest"]).read_text())
    tts_by_n = {ln["n"]: ln for ln in tts["lines"]}

    purged = purge_illegal_plates(plates_pkg, units)
    print(f"purged {len(purged)} illegal plates:", ", ".join(purged[:12]), "…" if len(purged) > 12 else "")
    banned = foreign_twin_ids(plates_pkg["plates"])
    print(f"banned {len(banned)} foreign-byte twin plates from tip selection")

    if not args.dry_run:
        dump(args.plates, plates_pkg)

    new_segments = []
    for seg in master["segments"]:
        # Always rebuild from the segment's unit_range; prefer existing v3 as
        # template for paths, else any cut pin currently in the master.
        old_cut_path = ROOT / seg["cut"]
        if not old_cut_path.is_file():
            raise SystemExit(f"missing cut {old_cut_path}")
        old = yaml.safe_load(old_cut_path.read_text())
        # If master already points at v4, keep plates/tts/sound paths from it.
        lo, hi = old["unit_range"]
        cut = author_segment(
            cut_template=old,
            units=units,
            plates_pkg=plates_pkg,
            lo=lo,
            hi=hi,
            tts_by_n=tts_by_n,
            banned_ids=banned,
        )
        out_name = re.sub(r"_cut(_v\d+)?\.yaml$", "_cut_v4.yaml", old_cut_path.name)
        out_path = old_cut_path.with_name(out_name)
        if args.dry_run:
            print(f"dry-run {seg['id']}: {len(cut['shots'])} shots → {out_name}")
            continue
        dump(out_path, cut)
        anim = f"out/video/{out_name.replace('_cut_v4.yaml', '_v4.mp4')}"
        new_segments.append(
            {
                **seg,
                "cut": str(out_path.relative_to(ROOT)),
                "animatic": anim,
            }
        )

    if args.dry_run:
        return 0

    master["segments"] = new_segments
    master["version_out"] = "out/video/ch02_master_fresh_v5.mp4"
    master["notes"] = (
        "Tip is out/video/ch02_master.mp4. fresh_v5 / cut_v4: place-locked "
        "description plates only; intention whys; D17 figurative lock; purged "
        "narration-sourced / metaphor-literal plates. Not chronological inventory."
    )
    dump(args.master, master)
    print("master updated → cut_v4 / animatic _v4 pins")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
