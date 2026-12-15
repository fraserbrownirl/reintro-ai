#!/usr/bin/env python3
"""Validate a directed cut YAML (see .cursor/skills/illustrated-audiobook-cut).

Usage:
  python3 scripts/validate_cut.py --cut movie/ch01_units_1-37_cut.yaml
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import yaml

from cut_timing import (
    MAX_HOLD_SECONDS,
    MAX_PRE_ROLL,
    PHRASE_WINDOW_TOLERANCE,
    build_spoken_spine,
    collect_pre_rolls,
    phrase_window,
    plate_staging_unit,
)
from derivation import OPERATORS
from scenery import SCENERY_KIND, phrase_is_literal
from thresholds import threshold

ROOT = Path(__file__).resolve().parents[1]
EPS = 0.05
SOFT_HOLD_SECONDS = threshold("hold.soft_seconds")
FLASH_HOLD_SECONDS = threshold("hold.flash_seconds")
AUTHOR_MIN_HOLD = threshold("hold.author_min")
FLASH_BURST_COUNT = int(threshold("hold.burst_count"))
UNIFORM_HOLD_FAIL = threshold("hold.uniform_share_fail")
D12_ANY_RATE_FAIL = threshold("d12.source_disjoint_rate_fail")
# Tip cuts whose why admits the algorithm are not directed (D1∩D3).
# Includes scaffold stems that evade first-N-token template clustering by
# numbering every why uniquely (#0 / #1 / …) while admitting bridging.
AUTO_WHY = re.compile(
    r"chronological|forward-only|next inventory|fair-?share|advance to next|"
    r"bridging still|place-hold|until\s+.+\s+inventory|"
    r"motivated return after(?:\s+inventory)?(?:\s+pool)?\s*cycle|"
    r"return after pool cycle|coverage for the spoken beat|"
    r"scene-coherent coverage",
    re.I,
)
# Leading scaffolding stripped before template-why prefix clustering so
# numbered unique whys cannot launder a stamped stem as directed.
WHY_NOISE = re.compile(
    r"^#\d+\s*"
    r"|^(?:under\s+)?S\d+\s*[–\-]\s*S\d+\s*"
    r'|^[“"][^”"]{0,90}[”"]\s*(?:…|\.\.\.)?\s*[—\-–]?\s*'
    r"|plate_S\d+_\d+\s*"
    r"|^\([^)]{0,40}\)\s*"
    r"|^(?:in-scene|bridging|place-hold|fresh(?:\s+angle)?)\s*[;:—\-–]?\s*",
    re.I,
)
SCAFFOLD_STEM = re.compile(
    r"(?:^|\b)(?:under\s+[“\"]|bridging still|place-hold|"
    r"in-scene\s+plate_|motivated return after|return after pool cycle)",
    re.I,
)
# Rotating multi-template stamp family (ch03 cut_v2 / ch04 cut_v1 / remade tip):
# no single stem hits 50% but a closed set of generator phrases covers the segment.
# Widen the set when a new paste-family ships green — never chase one stem.
STAMP_FAMILY = re.compile(
    r"same-scene body/place|"
    r"picture the beat|"
    r"reaction insert|"
    r"stay in .+ for |"
    r"angle plate_S\d+|"
    r"keep the speakers|"
    r"A/B return|"
    r"coverage on the exchange|"
    r"framing-safe swap|"
    r"\[framing-safe swap\]|"
    r"anti-wallpaper|"
    # ch04 free-TTS stamp set: paste stages_phrase / plate id under any VO
    r"^VO\s+[“\"].{0,90}[”\"]\s+needs\s+|"
    r"^claim\s+[“\"].{0,90}[”\"]\s*→\s*show\s+|"
    r"^under\s+[“\"].{0,90}[”\"]\s+keep\s+|"
    r"^narration spine:\s+[“\"]|"
    r"^make\s+[“\"].{0,90}[”\"]\s+visible via\s+|"
    r"readable in .+ habitat|"
    r"carried by plate_S\d+|"
    # ch04 remade-tip stamp set (evaded the paste-set above at 100%/0%):
    r"answers the line\s+[“\"]|"
    r"listener catches\s+[“\"]|"
    r"turn lands on\s+[“\"]|"
    r"pressure of\s+[“\"]|"
    r"reply beat\s+[“\"]|"
    r"^spoken\s+[“\"].{0,90}[”\"]\s+needs\s+(?:the\s+faces\s+in\s+)?.+readable|"
    r"needs the faces in .+ readable|"
    r"^picture carries\s+[“\"]|"
    r"^establish\s+[“\"].{0,90}[”\"]\s+with\s+|"
    r"^hold\s+.+\s+while VO says\s+[“\"]|"
    r"^beat\s+[“\"].{0,90}[”\"]\s*[—\-–]\s*.+stays on screen",
    re.I,
)
FRAMING_SWAP = re.compile(
    r"framing-safe swap|\[framing-safe swap\]|"
    r"swapped from framing-fail|\[framing-swap\]|"
    r"anti-wallpaper",
    re.I,
)
BRIDGING_META = re.compile(
    r"bridging stills?|until\s+.+\s+inventory\s+lands|"
    r"(?:using|with|via)\s+bridging|place-hold|place[_ -]?locked|"
    r"leftover inventory|out-of-scene leftovers|foreign\s+geography|"
    r"framing-safe swap|bridging still from|"
    r"prior-scene leftovers|earlier-place",
    re.I,
)
D12_RATE_FAIL = threshold("d12.undefended_rate_fail")
HOLD_P50_FAIL = threshold("hold.p50_fail")
STAMP_FAMILY_FAIL = threshold("why.stamp_family_fail")
PLACE_HOLD_RATE_FAIL = threshold("d4.place_hold_rate_fail")
D12_DEFENSE_STAMP_FAIL = threshold("d12.identical_defense_fail")
# Caption / PA / glue description staged under narration (class 1 / 28 smell).
CAPTION_STAGE = re.compile(
    r"^(hello|shut up|ping |and it'?s true|but that'?s okay|yes\.|no\.)",
    re.I,
)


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


def flash_hold_errors(durations: list[float]) -> list[str]:
    """Holds the eye cannot read, and runs of holds under the authoring floor.

    The 0.2s check in resolve_shots is only the assembler crash guard. A shot
    at or under hold.flash_seconds is a flash. A run of hold.burst_count shots
    each under hold.author_min is a burst even when each one clears the flash
    floor. One short beat between readable holds is a cut, not a burst.
    """
    errors: list[str] = []
    run = 0
    run_start = 0
    for i, dur in enumerate(durations):
        if dur <= FLASH_HOLD_SECONDS + 1e-3:
            errors.append(
                f"shot {i}: flash hold {dur:.2f}s ≤ {FLASH_HOLD_SECONDS:g}s — "
                f"a picture the eye cannot read (D5 / class 25)"
            )
        if dur < AUTHOR_MIN_HOLD - 1e-3:
            if run == 0:
                run_start = i
            run += 1
            if run == FLASH_BURST_COUNT:
                errors.append(
                    f"flash burst shots {run_start}–{i}: {FLASH_BURST_COUNT} "
                    f"consecutive holds under {AUTHOR_MIN_HOLD:g}s — authored "
                    f"below the floor (D5 / class 25)"
                )
                run = 0
        else:
            run = 0
    return errors


def resolve_shots(cut: dict, spine: list[dict]) -> list[dict]:
    by_n = {s["n"]: s for s in spine}
    resolved: list[dict] = []
    for i, sh in enumerate(cut["shots"]):
        fn = sh["from_spoken"]
        tn = sh.get("through_spoken", fn)
        if fn not in by_n:
            raise SystemExit(f"shot {i}: from_spoken S{fn} is not in the spoken bed")
        if tn not in by_n:
            raise SystemExit(f"shot {i}: through_spoken S{tn} is not in the spoken bed")
        start = by_n[fn]["start"] + float(sh.get("at_offset_seconds") or 0.0)
        if "hold_seconds" in sh and sh["hold_seconds"] is not None:
            end = start + float(sh["hold_seconds"])
        else:
            end = by_n[tn]["end"]
        if end <= start + 0.2:
            raise SystemExit(
                f"shot {i} ({sh['plate_id']}): duration too short ({end - start:.2f}s)"
            )
        resolved.append({**sh, "start": start, "end": end, "seconds": end - start})
    return resolved


def pictured_units(plates: dict[str, dict]) -> set[int]:
    """Units a plate was harvested from. Silence means the line authors no picture."""
    out: set[int] = set()
    for pl in plates.values():
        n = pl.get("source_unit_n")
        if n is not None:
            out.add(int(n))
    return out


def spoken_span(sh: dict, units: list[dict]) -> list[int]:
    fn = int(sh["from_spoken"])
    tn = int(sh.get("through_spoken", fn))
    return [
        n
        for n in range(fn, tn + 1)
        if 1 <= n <= len(units) and units[n - 1].get("bucket") in ("narration", "dialog")
    ]


def unpictured_continuation(
    sh: dict,
    pl: dict,
    units: list[dict],
    pictured: set[int],
    lo: int,
    hi: int,
) -> bool:
    """Same-scene plate sitting only on lines that author no picture (D4).

    The plate's own words still need a shot (P11). This is the further angle,
    or the hold, on speech the harvest left silent. A plate from outside the
    scene does not qualify, and neither does a shot that covers some other
    line's picture.
    """
    src = plate_staging_unit(pl) if pl.get("source_unit_n") is not None else None
    if src is None or not (lo <= int(src) <= hi):
        return False
    span = spoken_span(sh, units)
    if not span or int(src) in span:
        # A further angle may finish its own sentence once another shot has
        # already landed on the phrase. It may not cover some other line's picture.
        return bool(span) and all(n == int(src) or n not in pictured for n in span)
    return all(n not in pictured for n in span)


def pictures_missing_their_words(
    resolved: list[dict],
    plates: dict[str, dict],
    spine: list[dict],
    units: list[dict],
) -> list[str]:
    """Every scenery source used in the cut owes one shot on its own phrase."""
    by_n = {s["n"]: s for s in spine}
    grouped: dict[int, list[dict]] = {}
    sample: dict[int, dict] = {}
    for sh in resolved:
        pl = plates.get(sh.get("plate_id") or "") or {}
        if (pl.get("inventory_kind") or "") != SCENERY_KIND:
            continue
        src = plate_staging_unit(pl)
        grouped.setdefault(int(src), []).append(sh)
        sample.setdefault(int(src), pl)
    errors: list[str] = []
    for src, shs in grouped.items():
        pl = sample[src]
        entry = by_n.get(src)
        if entry is None:
            continue
        win = phrase_window(entry, units[src - 1].get("text") or "", pl.get("stages_phrase") or "")
        if win is None:
            continue
        tol = PHRASE_WINDOW_TOLERANCE
        if any(
            not (sh["end"] < win["start"] - tol or sh["start"] > win["end"] + tol)
            for sh in shs
        ):
            continue
        errors.append(
            f"S{src}'s picture never lands on its words "
            f"({shs[0].get('plate_id')}) — a hold under unpictured speech "
            f"does not replace the shot on the phrase (P11∩D4)"
        )
    return errors


def validate_phrase_timing(
    shots: list[dict],
    spine: list[dict],
    plates: dict[str, dict],
    units: list[dict],
    lo: int = 1,
    hi: int | None = None,
) -> tuple[list[str], list[str]]:
    """A picture harvested from spoken words must be on screen as they are said.

    Landing on the right sentence is not the same as landing on the right words:
    a scenic narration line can run twenty words, and the thing being described
    may arrive at its end. `phrase_window` maps the staged phrase onto the clip's
    measured speech, and a shot whose window misses it entirely is showing the
    warehouse before the narrator has mentioned any warehouse.

    Only plates that quote spoken words are timed this way (narration scenery,
    supplemental spectacle) — a description-sourced place plate is coverage and is
    governed by D4/D12 instead.
    """
    errors: list[str] = []
    warns: list[str] = []
    by_n = {s["n"]: s for s in spine}
    pictured = pictured_units(plates)
    scene_hi = hi if hi is not None else len(units)
    for i, sh in enumerate(shots):
        pl = plates.get(sh.get("plate_id") or "") or {}
        kind = pl.get("inventory_kind") or ""
        if kind not in (SCENERY_KIND, "supplemental_spectacle"):
            continue
        src = plate_staging_unit(pl)
        if src is None or not (1 <= int(src) <= len(units)):
            continue
        src = int(src)
        entry = by_n.get(src)
        if entry is None:
            continue
        win = phrase_window(entry, units[src - 1].get("text") or "", pl.get("stages_phrase") or "")
        if win is None:
            continue
        tol = PHRASE_WINDOW_TOLERANCE
        if sh["end"] < win["start"] - tol or sh["start"] > win["end"] + tol:
            if unpictured_continuation(sh, pl, units, pictured, lo, scene_hi):
                continue
            gap = (
                win["start"] - sh["end"]
                if sh["end"] < win["start"]
                else sh["start"] - win["end"]
            )
            early = sh["end"] < win["start"]
            errors.append(
                f"shot {i} ({sh['plate_id']}): stages words from S{src} that are "
                f"spoken at {win['start']:.1f}–{win['end']:.1f}s but the shot runs "
                f"{sh['start']:.1f}–{sh['end']:.1f}s — {gap:.1f}s "
                f"{'early' if early else 'late'}; move it onto the phrase with "
                f"at_offset_seconds (tolerance {tol:g}s)"
            )
        elif sh["start"] > win["end"] or sh["end"] < win["start"]:
            warns.append(
                f"WARN phrase timing shot {i} ({sh['plate_id']}): just off the "
                f"words it stages (phrase {win['start']:.1f}–{win['end']:.1f}s, "
                f"shot {sh['start']:.1f}–{sh['end']:.1f}s)"
            )
    return errors, warns


def validate_pre_rolls(shots: list[dict]) -> list[str]:
    """D9: pre_roll only on unit-opening shots, within cap, once per unit."""
    errors: list[str] = []
    claimed: dict[int, int] = {}
    for i, sh in enumerate(shots):
        if sh.get("pre_roll_seconds") is None:
            continue
        pr = float(sh["pre_roll_seconds"])
        pid = sh.get("plate_id")
        if pr <= 0:
            errors.append(f"shot {i} ({pid}): pre_roll_seconds must be > 0")
        if pr > MAX_PRE_ROLL + 1e-9:
            errors.append(
                f"shot {i} ({pid}): pre_roll_seconds {pr:.2f}s exceeds "
                f"D9 cap {MAX_PRE_ROLL}s"
            )
        if float(sh.get("at_offset_seconds") or 0.0) > 1e-9:
            errors.append(
                f"shot {i} ({pid}): pre_roll_seconds only legal when opening a "
                f"spoken unit (at_offset_seconds must be 0 / absent)"
            )
        fn = int(sh["from_spoken"])
        if fn in claimed:
            errors.append(
                f"shot {i} ({pid}): S{fn} already has pre_roll on shot {claimed[fn]} "
                f"— declare it once on the opening shot"
            )
        else:
            claimed[fn] = i
    return errors


_HASH_CACHE: dict[Path, str] = {}


def image_key(plates: dict[str, dict], plate_id: str) -> str:
    """Identity of the picture a shot puts on screen — pixels, not plate id.

    Two plate ids sharing a still_path, or holding byte-identical stills, are
    ONE image (D16). Falls back to the declared path when bytes are unreadable
    so a missing still cannot launder a duplicate.
    """
    rel = str((plates.get(plate_id) or {}).get("still_path") or "")
    if not rel:
        return f"plate:{plate_id}"
    path = ROOT / rel
    if path not in _HASH_CACHE:
        try:
            _HASH_CACHE[path] = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            _HASH_CACHE[path] = f"path:{rel}"
    return _HASH_CACHE[path]


def duplicate_image_groups(
    entries: list[tuple[str, str]],
    plates: dict[str, dict],
) -> list[list[tuple[str, str]]]:
    """Group shots that put the same image on screen.

    `entries` is [(label, plate_id)] in cut order; groups of size ≥2 are D16
    violations. There is no reuse budget, no dialogue-coverage exemption, and
    no cross-segment re-establish allowance — the fix is always harvest
    (D11 same-scene angles), never a return.
    """
    by_image: dict[str, list[tuple[str, str]]] = {}
    for label, pid in entries:
        by_image.setdefault(image_key(plates, pid), []).append((label, pid))
    dupes = [uses for uses in by_image.values() if len(uses) > 1]
    return sorted(dupes, key=lambda uses: -len(uses))


def duplicate_image_error(uses: list[tuple[str, str]], scope: str) -> str:
    ids = sorted({pid for _, pid in uses})
    where = ", ".join(label for label, _ in uses[:6])
    twin = f" (twin bytes across {', '.join(ids)})" if len(ids) > 1 else ""
    return (
        f"image {ids[0]}{twin}: on screen {len(uses)}× in {scope} "
        f"[{where}{'…' if len(uses) > 6 else ''}] — a movie may not use the "
        f"same image twice (D16); harvest {len(uses) - 1} more same-scene "
        f"angle(s) (D11) and cut each once"
    )


def hold_cap_errors(
    resolved: list[dict], plates: dict[str, dict]
) -> list[str]:
    """Photographic plates stay <= MAX_HOLD_SECONDS; source_figures hold their span once."""
    errors: list[str] = []
    for i, sh in enumerate(resolved):
        pid = sh["plate_id"]
        pl = plates.get(pid) or {}
        if pl.get("inventory_kind") == "source_figure":
            continue
        dur = float(sh["seconds"])
        if dur > MAX_HOLD_SECONDS + EPS:
            errors.append(
                f"shot {i} ({pid}): hold {dur:.2f}s exceeds hard "
                f"MAX_HOLD_SECONDS={MAX_HOLD_SECONDS:g}s (D5) — split with a "
                f"same-scene angle before the cap"
            )
    return errors


def ladder_exhausted_defect(
    cut: dict, plates: dict[str, dict], shots: list[dict], lo: int, hi: int
) -> str | None:
    """Why a `ladder_exhausted` declaration does not stand, or None if it does.

    D16 forbids repeating an image and D5 wants photographic holds in the 3–5s
    band; on a genuinely thin scene those two can deadlock. The only exit is a
    declared exhaustion of legal derivation operators ("no legal operator left")
    — without a fixed operator quota that forces object-inventing angles — and
    the cut must already be using every in-range photographic image it has.
    """
    decl = cut.get("ladder_exhausted")
    if not decl:
        return (
            "no `ladder_exhausted` declaration — holds above the band need one "
            "(D5∩D16), naming the scene, legal operators tried, and why no "
            "legal operator remains"
        )
    if isinstance(decl, dict):
        decl = [decl]
    for entry in decl:
        if not isinstance(entry, dict) or not entry.get("scene"):
            return "`ladder_exhausted` entries need a `scene`"
        tried = {str(o).strip().lower() for o in (entry.get("operators_tried") or [])}
        unknown = tried - set(OPERATORS)
        if unknown:
            return (
                f"scene {entry['scene']}: operators_tried names "
                f"{', '.join(sorted(unknown))} — not in the derivation "
                f"vocabulary ({', '.join(sorted(OPERATORS))})"
            )
        reason = str(
            entry.get("no_legal_operator_left") or entry.get("reason") or ""
        ).strip()
        if not tried and not reason:
            return (
                f"scene {entry['scene']}: `ladder_exhausted` must name the "
                f"legal `operators_tried` or state `no_legal_operator_left`"
            )
    used = {sh.get("plate_id") for sh in shots}
    # The unit a source screen opens is pictured by that screen. The generated
    # still harvested from the same unit is the stand-in it replaced, not idle
    # harvest the ladder still has to spend.
    screen_units = {
        int(pl["source_unit_n"])
        for pl in plates.values()
        if pl.get("inventory_kind") == "source_figure" and pl.get("source_unit_n")
    }
    idle = sorted(
        pid
        for pid, pl in plates.items()
        if pl.get("source_unit_n") is not None
        and lo <= int(pl["source_unit_n"]) <= hi
        and int(pl["source_unit_n"]) not in screen_units
        and pl.get("inventory_kind") != "source_figure"
        and pid not in used
        and (
            (ROOT / str(pl.get("still_path") or "")).is_file()
            or pl.get("_available") is True
        )
    )
    if idle:
        return (
            f"{len(idle)} in-range image(s) are still unused "
            f"({', '.join(idle[:5])}{'…' if len(idle) > 5 else ''}) — the ladder "
            f"is not exhausted while harvest is sitting idle"
        )
    return None


def description_pickup(
    sh: dict,
    pl: dict,
    units: list[dict],
    pre_rolls: dict[int, float],
) -> bool:
    """A description plate in the silence before the next spoken sentence.

    The description is the picture. It is not spoken. It may take the pickup
    before the following sentence and must be gone when that sentence starts.
    """
    src = plate_staging_unit(pl)
    if not (1 <= src <= len(units)):
        return False
    if units[src - 1].get("bucket") != "description":
        return False
    fn = int(sh["from_spoken"])
    tn = int(sh.get("through_spoken", fn))
    if fn != tn or fn <= src:
        return False
    for n in range(src + 1, fn):
        if units[n - 1].get("bucket") in ("narration", "dialog"):
            return False
    off = float(sh.get("at_offset_seconds") or 0.0)
    hold = float(sh.get("hold_seconds") or 0.0)
    pre = float(pre_rolls.get(fn) or 0.0)
    return hold > 0 and off >= -1e-3 and off + hold <= pre + 1e-3


def advisory_d12_and_captions(
    shots: list[dict],
    plates: dict[str, dict],
    units: list[dict] | None = None,
    lo: int = 1,
    hi: int | None = None,
) -> tuple[list[str], list[str]]:
    """Return (errors, warns) for D12 place/event signals and caption plates."""
    warns: list[str] = []
    errors: list[str] = []
    pictured = pictured_units(plates) if units else set()
    scene_hi = hi if hi is not None else (len(units) if units else 10**9)
    pre_rolls = collect_pre_rolls(shots) if units else {}
    prev_pid = None
    for i, sh in enumerate(shots):
        pid = sh.get("plate_id")
        if not pid:
            continue
        pl = plates.get(pid) or {}
        src = plate_staging_unit(pl) if pl.get("source_unit_n") is not None else None
        fn = int(sh["from_spoken"])
        tn = int(sh.get("through_spoken", fn))
        if src is not None:
            # The picture quotes a different sentence than the one being spoken.
            # A place hold may keep the picture already on screen, or a plate
            # from the neighbouring line, under words that author no picture.
            # A description plate may sit in the silence before the next
            # spoken sentence: that sentence is not its words, and the picture
            # is not spoken over them. Anything else is the wrong image.
            if src < fn or src > tn:
                why = sh.get("why") or ""
                far = src < fn - 2 or src > tn + 2
                holding = prev_pid is not None and prev_pid == pid
                continuation = bool(
                    units
                    and unpictured_continuation(sh, pl, units, pictured, lo, scene_hi)
                    and (holding or not far)
                )
                if FRAMING_SWAP.search(why) and far:
                    errors.append(
                        f"shot {i} ({pid}): framing-fail→foreign plate swap "
                        f"banned (D4∩D15 / class 15) — regenerate the fail "
                        f"still or harvest a same-scene angle; do not clear "
                        f"F1–F3 by substitution"
                    )
                elif continuation:
                    pass
                elif units and description_pickup(sh, pl, units, pre_rolls):
                    pass
                elif units and unpictured_continuation(
                    sh, pl, units, pictured, lo, scene_hi
                ):
                    errors.append(
                        f"shot {i} ({pid}): plate staging S{src} is a different "
                        f"picture under S{fn}–S{tn}, which it does not quote "
                        f"(D4∩D12 / class 29)"
                    )
                else:
                    errors.append(
                        f"shot {i} ({pid}): picture stages S{src} while "
                        f"S{fn}–S{tn} is spoken — the image is not the words "
                        f"(D12 / class 29)"
                    )
        phrase = (pl.get("stages_phrase") or "").strip()
        if units and CAPTION_STAGE.search(phrase):
            if any(
                1 <= n <= len(units)
                and units[n - 1].get("bucket") == "narration"
                for n in range(fn, tn + 1)
            ):
                warns.append(
                    f"WARN caption-plate shot {i} ({pid}): stages {phrase[:60]!r} "
                    f"under narration (audit class 1/28 — not place coverage)"
                )
        prev_pid = pid
    return errors, warns


def validate(cut_path: Path) -> list[str]:
    cut = yaml.safe_load(cut_path.read_text())
    if not isinstance(cut, dict):
        return [f"{cut_path}: not a mapping"]
    if "unit_range" not in cut:
        return [
            f"{cut_path.name}: missing unit_range — if this is a master YAML, "
            f"pass it to validate_cut (master recursion) or validate each segment cut"
        ]
    lo, hi = cut["unit_range"]
    plates_path = ROOT / cut["plates"]
    plates_pkg = yaml.safe_load(plates_path.read_text())
    from source_figures import manifest_path_for, merged_plates, screen_errors

    plates = {p["id"]: p for p in merged_plates(plates_pkg.get("plates") or [], plates_path)}
    tts = yaml.safe_load((ROOT / cut["tts_manifest"]).read_text())
    tts_by_n = {ln["n"]: ln for ln in tts["lines"]}
    units = yaml.safe_load((ROOT / cut["buckets"]).read_text())["units"]
    # Drop TTS lines whose units are no longer spoken.
    spoken_ns = {
        n
        for n, u in enumerate(units, 1)
        if lo <= n <= hi and u["bucket"] in ("narration", "dialog")
    }
    tts_by_n = {n: ln for n, ln in tts_by_n.items() if n in spoken_ns}

    errors: list[str] = []
    manifest_path = manifest_path_for(plates_path)
    if manifest_path is not None and manifest_path.is_file():
        manifest = yaml.safe_load(manifest_path.read_text()) or {}
        errors.extend(screen_errors(cut, plates, manifest))

    if not cut.get("scene_brief"):
        errors.append("missing scene_brief — write intention before plate IDs")
    if not cut.get("shots"):
        errors.append("no shots")

    shots = cut.get("shots") or []
    errors.extend(validate_pre_rolls(shots))

    def _why_stem(raw: str) -> str:
        s = re.sub(r"\s+", " ", (raw or "").strip().lower())
        # Strip numbered / cite / quote / plate scaffolding repeatedly.
        for _ in range(6):
            nxt = WHY_NOISE.sub("", s).strip(" —–-:;")
            if nxt == s:
                break
            s = nxt
        return s

    # Template-why detection: a directed cut's whys are per-shot judgments; a
    # generator's whys share a stamped prefix. Normalize away #N / S-range /
    # quoted VO so unique numbering cannot evade the ≥50% prefix FAIL.
    if len(shots) >= 8:
        from collections import Counter as _Counter
        prefixes = _Counter(
            " ".join(_why_stem(sh.get("why") or "").split(" ")[:4])
            for sh in shots if (sh.get("why") or "").strip()
        )
        if prefixes:
            top_prefix, top_n = prefixes.most_common(1)[0]
            if top_prefix and top_n / len(shots) >= 0.5:
                errors.append(
                    f"template whys: {top_n}/{len(shots)} shots share the why "
                    f"stem '{top_prefix}…' — generated, not directed "
                    f"(D1∩D3); author whys per shot from the spoken beat"
                )
        scaffold_n = sum(
            1 for sh in shots if SCAFFOLD_STEM.search(sh.get("why") or "")
        )
        if scaffold_n / len(shots) >= 0.5:
            errors.append(
                f"scaffold whys: {scaffold_n}/{len(shots)} shots match "
                f"bridging/under-hold/in-scene-plate stems — generated, not "
                f"directed (D1∩D3); harvest in-scene inventory then re-cut"
            )

    # Tip notes / brief that admit bridging are harvest-starvation, not direction.
    meta_blob = " ".join(
        [
            str(cut.get("notes") or ""),
            str(cut.get("authored_by") or ""),
            " ".join(
                str(b.get("intention") or "")
                for b in (cut.get("scene_brief") or [])
                if isinstance(b, dict)
            ),
        ]
    )
    if BRIDGING_META.search(meta_blob):
        errors.append(
            "cut notes/scene_brief admit bridging / inventory starvation — "
            "harvest blocker, not tip-grade (D4∩D16); do not pin in a master"
        )

    auto_why_shots = 0
    for i, sh in enumerate(shots):
        why = (sh.get("why") or "").strip()
        if not why:
            errors.append(f"shot {i} ({sh.get('plate_id')}): empty why — drop it or justify it")
        elif AUTO_WHY.search(why):
            auto_why_shots += 1
            errors.append(
                f"shot {i} ({sh.get('plate_id')}): algorithmic why banned "
                f"(D1∩D3) — {why[:80]}"
            )
        pid = sh.get("plate_id")
        if pid not in plates:
            errors.append(f"shot {i}: unknown plate_id {pid}")
        elif not (ROOT / plates[pid]["still_path"]).is_file():
            errors.append(f"shot {i}: missing still {plates[pid]['still_path']}")
        else:
            pl = plates[pid]
            src = pl.get("source_unit_n")
            kind = pl.get("inventory_kind") or ""
            if src is not None and 1 <= int(src) <= len(units):
                ub = units[int(src) - 1].get("bucket")
                if ub != "description" and kind == SCENERY_KIND:
                    # Narrated scenery is legal inventory, but the marking is
                    # only worth what its evidence is: quoted words + the
                    # committed sheet the judgment came from (R-P5).
                    phrase = pl.get("stages_phrase") or ""
                    sheet = str(pl.get("harvest_sheet") or "")
                    if not phrase_is_literal(units[int(src) - 1].get("text") or "", phrase):
                        errors.append(
                            f"shot {i} ({pid}): marked narration_scenery but its "
                            f"stages_phrase is not quoted from S{src} (R-P3) — "
                            f"the marking is unearned"
                        )
                    if not sheet or not (ROOT / sheet).is_file():
                        errors.append(
                            f"shot {i} ({pid}): marked narration_scenery with no "
                            f"existing harvest_sheet — scenery harvest is judged "
                            f"and committed, never stamped (R-P5); run "
                            f"validate_scenery_harvest.py"
                        )
                elif ub != "description" and kind != "supplemental_spectacle":
                    errors.append(
                        f"shot {i} ({pid}): source S{src} is live bucket "
                        f"{ub!r} — not a legal harvest (D17 / R-P10); purge, or "
                        f"mark narration_scenery (judged, with sheet) / "
                        f"supplemental_spectacle (concrete D10 event)"
                    )
    if auto_why_shots and auto_why_shots >= max(3, len(shots) // 2):
        errors.append(
            f"segment is an algorithmic dump: {auto_why_shots}/{len(shots)} "
            f"shots have chronological/forward-only/bridging whys — not "
            f"tip-grade (D1∩D3)"
        )
    authored = (cut.get("authored_by") or "").strip().lower()
    if authored == "judgment" and shots:
        scaffoldish = sum(
            1
            for sh in shots
            if AUTO_WHY.search(sh.get("why") or "")
            or SCAFFOLD_STEM.search(sh.get("why") or "")
        )
        if scaffoldish / len(shots) >= 0.5:
            errors.append(
                f"authored_by: judgment but {scaffoldish}/{len(shots)} shots "
                f"are scaffold-shaped — label scaffold or re-author (D1∩D3)"
            )

    # D16: one image, once. Keyed on delivered bytes, so twin stills under
    # different plate ids cannot launder a repeat.
    shot_entries = [
        (f"shot {i}", pid)
        for i, sh in enumerate(shots)
        if (pid := sh.get("plate_id"))
    ]
    errors.extend(
        duplicate_image_error(uses, "this segment")
        for uses in duplicate_image_groups(shot_entries, plates)
    )

    if errors:
        return errors

    pre_rolls = collect_pre_rolls(shots)
    try:
        spine = build_spoken_spine(
            units, lo, hi, tts_by_n, pre_rolls, ffprobe_duration, ROOT
        )
        resolved = resolve_shots(cut, spine)
    except SystemExit as e:
        return [str(e)]

    total = spine[-1]["end"]
    if abs(resolved[0]["start"] - 0.0) > EPS:
        errors.append(f"first shot must start at 0 (got {resolved[0]['start']:.3f})")
    if abs(resolved[-1]["end"] - total) > EPS:
        errors.append(
            f"last shot must end at VO bed {total:.3f}s (got {resolved[-1]['end']:.3f})"
        )
    for i in range(len(resolved) - 1):
        gap = resolved[i + 1]["start"] - resolved[i]["end"]
        if abs(gap) > EPS:
            errors.append(
                f"gap/overlap {gap:+.3f}s between shot {i} ({resolved[i]['plate_id']}) "
                f"and shot {i + 1} ({resolved[i + 1]['plate_id']})"
            )

    errors.extend(
        flash_hold_errors([float(sh["seconds"]) for sh in resolved])
    )
    errors.extend(hold_cap_errors(resolved, plates))

    covered = set()
    for sh in resolved:
        for s in spine:
            if s["start"] < sh["end"] - 1e-6 and s["end"] > sh["start"] + 1e-6:
                covered.add(s["n"])
    missing_spoken = [s["n"] for s in spine if s["n"] not in covered]
    if missing_spoken:
        errors.append(f"spoken units with no picture: {missing_spoken}")

    photo_resolved = [
        (i, sh)
        for i, sh in enumerate(resolved)
        if (plates.get(sh["plate_id"]) or {}).get("inventory_kind") != "source_figure"
    ]
    long_holds = [
        (i, sh) for i, sh in photo_resolved
        if SOFT_HOLD_SECONDS - EPS <= float(sh["seconds"]) <= MAX_HOLD_SECONDS + EPS
    ]
    for i, sh in long_holds:
        print(
            f"WARN long hold shot {i} ({sh['plate_id']}): {float(sh['seconds']):.2f}s "
            f"— {MAX_HOLD_SECONDS:g}s is a cap, not a target; prefer a second angle "
            f"(D11) or supplemental plate (D16 / audit class 25)"
        )
    if photo_resolved:
        durs = sorted(float(sh["seconds"]) for _, sh in photo_resolved)
        p50 = durs[len(durs) // 2]
        print(
            f"INFO hold stats: shots={len(durs)} p50={p50:.2f}s "
            f"max={durs[-1]:.2f}s long(>={SOFT_HOLD_SECONDS:g}s)={len(long_holds)}"
        )
        if p50 >= HOLD_P50_FAIL - EPS:
            invalid = ladder_exhausted_defect(cut, plates, resolved, lo, hi)
            if invalid:
                errors.append(
                    f"hold p50={p50:.2f}s ≥ {HOLD_P50_FAIL:g}s — authored above "
                    f"the 3–5s band toward the 12s cap (D5∩D16 / class 25); "
                    f"redo with 3–5s holds and more derived angles. {invalid}"
                )
            else:
                print(
                    f"WARN hold p50={p50:.2f}s ≥ {HOLD_P50_FAIL:g}s, allowed by a "
                    f"`ladder_exhausted` declaration with every in-range image in "
                    f"use — long holds here are a thin-scene admission, so give "
                    f"them motion the plate was granted, not a frozen frame"
                )
        # Uniform-hold metronome: riding under p50≥8 by setting every shot to
        # the same 6–7s value is the same class defect as authoring to the cap.
        hold_counts = Counter(round(float(sh["seconds"]), 2) for _, sh in photo_resolved)
        mode_hold, mode_n = hold_counts.most_common(1)[0]
        if len(photo_resolved) >= 8 and mode_n / len(photo_resolved) >= UNIFORM_HOLD_FAIL:
            errors.append(
                f"uniform hold {mode_hold:g}s on {mode_n}/{len(photo_resolved)} shots "
                f"(≥{UNIFORM_HOLD_FAIL:.0%}) — metronome authoring, not directed "
                f"3–5s judgment (D5∩D16 / class 25); vary holds with the beat"
            )

    # Rotating multi-template stamp family: evade single-stem ≥50% by cycling
    # a closed set of generator phrases (ch03 cut_v2 failure mode).
    if len(shots) >= 8:
        stamp_n = sum(
            1 for sh in shots if STAMP_FAMILY.search(sh.get("why") or "")
        )
        if stamp_n / len(shots) >= STAMP_FAMILY_FAIL:
            errors.append(
                f"stamp-family whys: {stamp_n}/{len(shots)} shots match a "
                f"closed generator phrase set (same-scene body/place / "
                f"picture the beat / stay in… / angle plate_… / A/B return / "
                f"framing-safe swap…) — scaffold evasion (D1∩D3 / class 16); "
                f"author content-specific intentions"
            )
        for i, sh in enumerate(shots):
            if FRAMING_SWAP.search(sh.get("why") or ""):
                errors.append(
                    f"shot {i} ({sh.get('plate_id')}): framing-fail swap "
                    f"admission banned (class 15) — { (sh.get('why') or '')[:70] }"
                )

    # Zero in-range inventory under a long spoken bed = harvest blocker.
    # place_hold+d12_defense is NOT in-range coverage — that was the ch04
    # laundering move (stamp every shot, zero harvest, green gate). True
    # D4 place-family holds still warn via D12 advisory; they do not clear
    # a harvest blocker.
    in_range = 0
    for sh in shots:
        pl = plates.get(sh.get("plate_id") or "") or {}
        if pl.get("source_unit_n") is None:
            continue
        src = plate_staging_unit(pl)
        if lo - 2 <= int(src) <= hi + 2:
            in_range += 1
    if shots and in_range == 0 and len(shots) >= 4:
        errors.append(
            f"zero in-range plates (unit_range S{lo}–S{hi}) across "
            f"{len(shots)} shots — harvest blocker (D16); do not bridge "
            f"foreign / prior-scene leftovers under this spoken bed "
            f"(place_hold+d12_defense does not count as inventory)"
        )

    # place_hold+d12_defense rate: a directed cut rarely needs the flag;
    # stamping it on a plurality of shots is gate-optimizing, not D4.
    if len(shots) >= 8:
        ph_n = sum(
            1
            for sh in shots
            if sh.get("place_hold") and (sh.get("d12_defense") or "").strip()
        )
        if ph_n / len(shots) >= PLACE_HOLD_RATE_FAIL:
            errors.append(
                f"place_hold+d12_defense on {ph_n}/{len(shots)} shots "
                f"(≥{PLACE_HOLD_RATE_FAIL:.0%}) — defense laundering "
                f"(D4∩D12 / class 1+16); harvest in-scene inventory and "
                f"cut to spoken claims, do not stamp prior-segment leftovers"
            )
        from collections import Counter as _DefCounter

        def_counts = _DefCounter(
            (sh.get("d12_defense") or "").strip()
            for sh in shots
            if (sh.get("d12_defense") or "").strip()
        )
        for text, n in def_counts.most_common(3):
            if n >= D12_DEFENSE_STAMP_FAIL:
                errors.append(
                    f"identical d12_defense on {n} shots "
                    f"(≥{D12_DEFENSE_STAMP_FAIL}) — generator stamp, not "
                    f"per-shot place judgment (D1∩D3 / class 16); "
                    f"'{text[:70]}…'"
                )
                break

    advisory_errs, advisory_warns = advisory_d12_and_captions(
        shots, plates, units=units, lo=lo, hi=hi
    )
    for w in advisory_warns:
        print(w)
    phrase_errs, phrase_warns = validate_phrase_timing(
        resolved, spine, plates, units, lo=lo, hi=hi
    )
    errors.extend(phrase_errs)
    errors.extend(pictures_missing_their_words(resolved, plates, spine, units))
    for w in phrase_warns:
        print(w)
    # High undefended D12 rate for plates OUTSIDE the segment range.
    # place_hold+d12_defense no longer clears the rate — stamped defenses
    # were the ch04 evasion.
    undefended_d12 = 0
    # In-segment source-disjoint flood: cycling any in-range plate under any
    # VO (85–98% D12 WARN) while out-of-segment rate stays 0 — remade-tip
    # evasion after place_hold was banned. Occasional D4 place holds are fine;
    # a majority of shots with source far from the spoken span is rotation.
    any_d12 = 0
    for i, sh in enumerate(shots):
        pl = plates.get(sh.get("plate_id") or "") or {}
        src_raw = pl.get("source_unit_n")
        if src_raw is None:
            continue
        src = plate_staging_unit(pl)
        fn = int(sh["from_spoken"])
        tn = int(sh.get("through_spoken", fn))
        if not (int(src) < fn - 2 or int(src) > tn + 2):
            continue
        if FRAMING_SWAP.search(sh.get("why") or ""):
            continue
        if unpictured_continuation(sh, pl, units, pictured_units(plates), lo, hi):
            continue
        any_d12 += 1
        if lo - 2 <= int(src) <= hi + 2:
            continue  # in-segment — counted in any_d12 only
        undefended_d12 += 1
    if len(shots) >= 8 and undefended_d12 / len(shots) >= D12_RATE_FAIL:
        errors.append(
            f"out-of-segment D12 rate {undefended_d12}/{len(shots)} "
            f"(≥{D12_RATE_FAIL:.0%}) — plates are outside S{lo}–S{hi} "
            f"(D4∩D12 / class 1); harvest in-scene inventory — "
            f"place_hold+d12_defense does not clear this rate"
        )
    if len(shots) >= 8 and any_d12 / len(shots) >= D12_ANY_RATE_FAIL:
        errors.append(
            f"source-disjoint D12 rate {any_d12}/{len(shots)} "
            f"(≥{D12_ANY_RATE_FAIL:.0%}) — inventory fair-share under foreign "
            f"VO, not directed place holds (D4∩D12 / class 1∩16); keep most "
            f"shots near their plate's source unit or defend rare D4 holds"
        )
    errors.extend(advisory_errs)

    return errors


def validate_master(master_path: Path) -> list[str]:
    """Recurse tip master segments[].cut."""
    from source_figures import merged_plates

    doc = yaml.safe_load(master_path.read_text())
    if not isinstance(doc, dict) or "segments" not in doc:
        return [f"{master_path.name}: not a master YAML (no segments)"]
    errors: list[str] = []
    for seg in doc["segments"]:
        rel = seg.get("cut")
        if not rel:
            errors.append(f"segment {seg.get('id')}: missing cut")
            continue
        cut_path = ROOT / rel
        if not cut_path.is_file():
            errors.append(f"segment {seg.get('id')}: missing {rel}")
            continue
        print(f"— segment {seg.get('id')} → {rel}")
        errs = validate(cut_path)
        for e in errs:
            errors.append(f"{seg.get('id')}: {e}")

    # D16 across the movie: an image belongs to exactly one shot of one segment.
    # Per-segment validation already reports repeats inside a segment; here we
    # report only images that cross segments, so the same defect is not listed
    # twice.
    entries: list[tuple[str, str]] = []
    plates: dict[str, dict] = {}
    seg_of_label: dict[str, str] = {}
    for seg in doc["segments"]:
        cut_path = ROOT / seg.get("cut", "")
        if not cut_path.is_file():
            continue
        cut = yaml.safe_load(cut_path.read_text())
        plates_rel = cut.get("plates")
        if plates_rel:
            pkg = yaml.safe_load((ROOT / plates_rel).read_text()) or {}
            for p in merged_plates(pkg.get("plates") or [], ROOT / plates_rel):
                plates.setdefault(p["id"], p)
        sid = seg.get("id") or cut_path.stem
        for i, sh in enumerate(cut.get("shots") or []):
            pid = sh.get("plate_id")
            if not pid:
                continue
            label = f"{sid} shot {i}"
            seg_of_label[label] = sid
            entries.append((label, pid))
    for uses in duplicate_image_groups(entries, plates):
        if len({seg_of_label[label] for label, _ in uses}) > 1:
            errors.append(duplicate_image_error(uses, "this movie"))
    return errors


def picture_fixture_errors(spec: str) -> list[str]:
    """One shot, no audio: does the picture quote the words being spoken?"""
    parts = [p.strip() for p in spec.split(",")]
    if len(parts) != 4:
        raise SystemExit(
            "--picture-fixture expects src,from,through,pictured "
            "(pictured may be empty or 5+6)"
        )
    src, fn, tn = (int(parts[0]), int(parts[1]), int(parts[2]))
    pictured_ns = [int(p) for p in parts[3].split("+") if p]
    hi = max(src, fn, tn, *(pictured_ns or [1]))
    units = [{"bucket": "narration", "text": "A sentence."} for _ in range(hi)]
    plates = {"shown": {"id": "shown", "source_unit_n": src, "stages_phrase": "elsewhere"}}
    for n in pictured_ns:
        plates[f"own{n}"] = {"id": f"own{n}", "source_unit_n": n}
    shots = [{"plate_id": "shown", "from_spoken": fn, "through_spoken": tn, "why": ""}]
    errors, _warns = advisory_d12_and_captions(shots, plates, units, lo=1, hi=hi)
    return errors


def d5_fixture_errors(path: Path) -> list[str]:
    """Audio-free D5/D16 fixture: hold caps, source_figure exemption, ladder_exhausted."""
    doc = yaml.safe_load(path.read_text()) or {}
    plates = {p["id"]: p for p in (doc.get("plates") or [])}
    shots = list(doc.get("shots") or [])
    lo, hi = doc.get("unit_range") or [1, 100]
    errors: list[str] = []
    errors.extend(flash_hold_errors([float(sh["seconds"]) for sh in shots]))
    errors.extend(hold_cap_errors(shots, plates))
    photo = [
        sh
        for sh in shots
        if (plates.get(sh["plate_id"]) or {}).get("inventory_kind") != "source_figure"
    ]
    if photo:
        durs = sorted(float(sh["seconds"]) for sh in photo)
        p50 = durs[len(durs) // 2]
        if p50 >= HOLD_P50_FAIL - EPS:
            invalid = ladder_exhausted_defect(doc, plates, shots, int(lo), int(hi))
            if invalid:
                errors.append(
                    f"hold p50={p50:.2f}s ≥ {HOLD_P50_FAIL:g}s — {invalid}"
                )
    return errors


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cut", type=Path)
    ap.add_argument(
        "--hold-fixture",
        help="Comma-separated shot durations. Checks the flash floor only, "
        "so a case can prove the burst rule without audio.",
    )
    ap.add_argument(
        "--picture-fixture",
        help="src,from,through,pictured. pictured is '+' joined unit numbers "
        "that have their own plate. Proves a shot of the wrong sentence fails "
        "without audio.",
    )
    ap.add_argument(
        "--d5-fixture",
        type=Path,
        help="YAML fixture proving D5 hold caps, source_figure span holds, "
        "and ladder_exhausted without audio.",
    )
    args = ap.parse_args()
    if args.d5_fixture:
        fp = args.d5_fixture if args.d5_fixture.is_absolute() else ROOT / args.d5_fixture
        errors = d5_fixture_errors(fp)
        if errors:
            print("FAIL cut validation:")
            for e in errors:
                print(f"  - {e}")
            sys.exit(1)
        print(f"PASS d5 fixture ({fp.name})")
        return
    if args.picture_fixture:
        errors = picture_fixture_errors(args.picture_fixture)
        if errors:
            print("FAIL cut validation:")
            for e in errors:
                print(f"  - {e}")
            sys.exit(1)
        print("PASS picture fixture")
        return
    if args.hold_fixture:
        durations = [float(part) for part in args.hold_fixture.split(",") if part.strip()]
        errors = flash_hold_errors(durations)
        if errors:
            print("FAIL cut validation:")
            for e in errors:
                print(f"  - {e}")
            sys.exit(1)
        print(f"PASS hold fixture ({len(durations)} shots)")
        return
    if args.cut is None:
        print("FAIL: pass --cut, --hold-fixture, or --picture-fixture", file=sys.stderr)
        sys.exit(2)
    path = args.cut if args.cut.is_absolute() else ROOT / args.cut
    if not path.is_file():
        print(f"FAIL: cut/master not found: {path}", file=sys.stderr)
        sys.exit(1)
    peek = yaml.safe_load(path.read_text())
    if isinstance(peek, dict) and "segments" in peek and "unit_range" not in peek:
        errors = validate_master(path)
        label = f"master {args.cut}"
    else:
        errors = validate(path)
        label = f"cut: {args.cut}"
    if errors:
        print("FAIL cut validation:")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)
    print(f"PASS {label}")


if __name__ == "__main__":
    main()
