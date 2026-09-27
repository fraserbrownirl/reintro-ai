#!/usr/bin/env python3
"""Append-only auto plate inventory for ch02 description units.

Default: one `plate_S{n}_1` per stageable description unit. Composition classes
rotate across new plates (wide / medium / close / ots / environment) so a fresh
harvest cannot recreate the medium monoculture that failed v4.

CRITICAL: this script must NOT rewrite framing/prompt on an existing plate id.
Relabeling a medium still as "wide" Goodharts validate_plate_variety. Changing
composition means GenerateImage + replace the PNG, then edit the YAML entry by
hand (or a regenerate workflow that overwrites still bytes too).
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import yaml

from framing import CANVAS_AR, SAFE_AREA_BRIEF

ROOT = Path(__file__).resolve().parents[1]

PORTRAIT = "refs/manfred/master_portrait.png"
TQ = "refs/manfred/master_three_quarter.png"
FULL = "refs/manfred/master_full_body.png"
ANNETTE = "refs/annette/canonical.png"
PAMELA = "refs/pamela/canonical.png"
AINEKO = "refs/aineko/canonical.png"


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def pick_phrase(text: str) -> str:
    t = norm(text)
    if len(t) <= 90:
        return t
    # Prefer a clause around a visual verb
    for m in re.finditer(
        r"[^.!?]{10,90}(?:stands?|walks?|sits?|enters?|turns?|holds?|wears?|hangs?)[^.!?]{0,40}",
        t,
        re.I,
    ):
        phrase = m.group(0).strip(" ,;:")
        if phrase.lower() in t.lower() or phrase in t:
            # ensure literal substring
            if phrase in t:
                return phrase
    # First ~12 words that appear as a contiguous substring
    words = t.split()
    for n in range(min(14, len(words)), 5, -1):
        cand = " ".join(words[:n])
        if cand in t:
            return cand
    return t[:80]


def pick_refs(text: str) -> list[str]:
    tl = text.lower()
    refs: list[str] = []
    if "annette" in tl:
        refs.append(ANNETTE)
    if "pamela" in tl or re.search(r"\bpam\b", tl):
        refs.append(PAMELA)
    if "aineko" in tl or ("cat" in tl and "monster" in tl):
        refs.append(AINEKO)
    if "manfred" in tl or not refs:
        refs.insert(0, TQ if "face" in tl or "glasses" in tl else PORTRAIT)
    # dedupe preserve order
    out: list[str] = []
    for r in refs:
        if r not in out:
            out.append(r)
    return out[:3]


def is_excluded(u: dict) -> str | None:
    t = u["text"].strip()
    if t == "* * *":
        return "scene break '* * *' — structural separator, never a still"
    if re.fullmatch(
        r"(he|she|it|they|Manfred|Annette|Pam|Pamela|Gianni|Aineko)\s+"
        r"(says?|asks?|replies?|mumbles?|sighs?|whispers?|snaps?|explains?)\.?",
        t,
        re.I,
    ):
        return "dialog-attribution fragment — pure speech tag"
    if len(t.split()) <= 4 and re.search(
        r"\b(says?|asks?|replies?|mumbles?|chirpily|placidly)\b", t, re.I
    ):
        return "dialog-attribution fragment — short speech tag"
    if re.search(r"\b(accent|sounds as |chirpily)\b", t, re.I) and len(t.split()) <= 20:
        return "audio-only description (voice quality) — nothing to stage"
    return None


# Composition cycle for NEW plates only. Keywords must match the GenerateImage
# brief and the delivered still — never used as a YAML-only relabel.
COMPOSITION_CYCLE = [
    (
        "Wide establishing shot, grounded location light",
        "subjects small in a true wide / establishing frame; environment dominates",
    ),
    (
        "Medium mid-shot waist-up, grounded location light",
        "waist-up medium mid-shot; subject eyes look within the scene, never into the lens",
    ),
    (
        "Close-up insert, tight detail, grounded location light",
        "close-up / insert; face or prop detail fills the frame",
    ),
    (
        "Over-the-shoulder shot from behind, grounded location light",
        "true over-the-shoulder: foreground shoulder/head large; midground subject ahead",
    ),
    (
        "Environment only, unpeopled place, grounded location light",
        "environment only — empty / no people / unpeopled; place alone",
    ),
]


def make_prompt(phrase: str, framing: str, full: str, size_brief: str) -> str:
    return (
        f"{framing}. {size_brief}. 16:9 photoreal cinematic still staging only "
        f'this line of description: "{phrase}". Wider context for continuity: '
        f"{norm(full)}. Grounded realism, no caption text, no logos. "
        f"{SAFE_AREA_BRIEF}"
    )


def literal_phrase(u: dict, phrase: str) -> str:
    if phrase in u["text"]:
        return phrase
    nt = u["text"]
    m = re.match(r"\s*(.{20,100}?)(?:\.|$)", nt)
    chunk = (m.group(1) if m else nt[:80]).strip()
    for L in range(len(chunk), 8, -1):
        if chunk[:L] in nt:
            return chunk[:L]
    return nt.strip()[:40]


def main() -> int:
    ap = argparse.ArgumentParser(
        description=(
            "Append missing plate_S{n}_1 entries into ch02_plates_auto.yaml. "
            "Never rewrites existing framing/prompt (no classifier-bait relabel)."
        )
    )
    ap.add_argument("--buckets", type=Path, default=ROOT / "movie" / "ch02_buckets_v1.yaml")
    ap.add_argument("--from", dest="lo", type=int, default=1)
    ap.add_argument("--to", dest="hi", type=int, default=921)
    ap.add_argument(
        "--out",
        type=Path,
        default=ROOT / "movie" / "ch02_plates_auto.yaml",
    )
    args = ap.parse_args()
    buckets_path = args.buckets if args.buckets.is_absolute() else ROOT / args.buckets
    units = yaml.safe_load(buckets_path.read_text())["units"]
    by_n = {i + 1: u for i, u in enumerate(units)}

    out = args.out if args.out.is_absolute() else ROOT / args.out
    existing: dict = {}
    if out.exists():
        existing = yaml.safe_load(out.read_text()) or {}
    plates: list[dict] = list(existing.get("plates") or [])
    by_id = {p["id"]: p for p in plates}

    stageable: list[int] = []
    excluded: list[dict] = []
    added = 0
    cycle_i = sum(1 for p in plates if str(p.get("id", "")).endswith("_1"))

    for n in range(args.lo, args.hi + 1):
        u = by_n[n]
        if u["bucket"] != "description":
            continue
        reason = is_excluded(u)
        if reason:
            excluded.append({"n": n, "id": u["id"], "reason": reason})
            continue
        stageable.append(n)
        pid = f"plate_S{n}_1"
        if pid in by_id:
            # Preserve existing entry — do not rewrite framing/prompt/still.
            continue
        phrase = pick_phrase(u["text"])
        if phrase not in u["text"] and phrase not in norm(u["text"]):
            words = norm(u["text"]).split()
            phrase = " ".join(words[: min(10, len(words))])
            if phrase not in norm(u["text"]):
                nt = norm(u["text"])
                w = nt.split()
                phrase = " ".join(w[: min(8, len(w))])
        framing, size_brief = COMPOSITION_CYCLE[cycle_i % len(COMPOSITION_CYCLE)]
        cycle_i += 1
        refs = pick_refs(u["text"])
        still = f"out/ch02/stills/{pid}.png"
        entry = {
            "id": pid,
            "source_unit_n": n,
            "source_unit_id": u["id"],
            "bucket": "description",
            "stages_phrase": literal_phrase(u, phrase),
            "description_text": norm(u["text"]),
            "framing": framing,
            "prompt": make_prompt(phrase, framing, u["text"], size_brief),
            "reference_images": refs,
            "still_path": still,
            "reuse_of": None,
            "generator": "cursor_generate_image",
            "aspect_ratio": "16:9",
        }
        plates.append(entry)
        by_id[pid] = entry
        added += 1

    pkg = {
        "package_id": existing.get("package_id") or f"ch02_plates_{args.lo}-{args.hi}",
        "unit_range": existing.get("unit_range") or [args.lo, args.hi],
        "prompt_source": "description_only",
        "derivation_rules": {
            "R-P1": "every stageable description unit gets >=1 shot",
            "R-P2": (
                "append-only auto: new _1 plates cycle composition classes; "
                "multi-angle / regenerate is hand harvest — never relabel stills"
            ),
            "R-P3": "stages_phrase must be a literal substring of the source unit",
            "R-P4": "only declared exclusions may lack coverage",
            "R-P5": "prompts carry the 16:9 safe-area brief",
        },
        "delivery_contract": {
            "canvas_ar": round(CANVAS_AR, 4),
            "gate": "scripts/validate_plates.py",
            "safe_area_brief": SAFE_AREA_BRIEF,
        },
        "character_ref_root": "refs/manfred/",
        "generator": "cursor_generate_image",
        "notes": existing.get("notes")
        or (
            "Append-only ch02 inventory. Existing framing/prompt preserved. "
            "Composition change requires regenerating the still."
        ),
        "stageable_units": stageable,
        "excluded_units": excluded,
        "plate_count": len(plates),
        "plates": plates,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml.safe_dump(pkg, sort_keys=False, allow_unicode=True, width=100))
    bad = [p for p in plates if p["stages_phrase"] not in by_n[p["source_unit_n"]]["text"]]
    print(
        f"wrote {out.relative_to(ROOT)} plates={len(plates)} added={added} "
        f"excluded={len(excluded)} bad_phrase={len(bad)}"
    )
    if bad[:5]:
        for p in bad[:5]:
            print(" BAD", p["id"], repr(p["stages_phrase"][:50]))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
