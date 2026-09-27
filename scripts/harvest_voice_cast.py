#!/usr/bin/env python3
"""Harvest speaker characterization cues from the source script.

System-fix rationale (see CLAUDE.md "System fixes, not isolated fixes"):
voice casting is a *derived* artifact. Any accent / nationality / voice-quality
cue stated in the text is a casting constraint, not a taste call. This script
surfaces every such cue with an S-cite so casting cannot silently miss one, and
`validate_voice_cast.py` fails the render when a cue is unacknowledged or the
assigned voice cannot express it.

Usage:
  python3 scripts/harvest_voice_cast.py
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BUCKETS = ROOT / "movie" / "ch01_buckets_v1.yaml"
DEFAULT_OUT = ROOT / "data" / "voice_cast_cues.yaml"

# trait -> regex over unit text. Deliberately narrow: these are *stated* vocal
# facts, not inferred vibes.
#
# A quality word sitting in front of "voice" ("gnarly voice") is the same kind
# of fact as "voice is/sounds". Function words are excluded so "the voice" and
# "his voice" are not cues. Whisper, shout, and "said softly" are stated
# delivery, so they are voice_quality and the gate has to see an acknowledgment.
# speech_mode stays the channel (a phone, a translator), which is advisory.
_NOT_A_QUALITY = (
    "the|his|her|their|its|a|an|this|that|my|your|our|no|any|every|other|"
    "same|one|human|inner|own|whose|which"
)
CUE_PATTERNS: list[tuple[str, str]] = [
    ("accent", r"\b(\w+)\s+accent\b"),
    ("accent", r"\baccent\b"),
    ("voice_quality", r"\bvoice (?:at the other end |isn't|is|sounds)\b"),
    ("voice_quality", r"\bsounds as \w+ as\b"),
    ("voice_quality", rf"\b(?!(?:{_NOT_A_QUALITY})\b)\w+\s+voice\b"),
    ("voice_quality", r"\bwhisper(?:ing|ed|s)?\b"),
    ("voice_quality", r"\bshout(?:ing|ed|s)?\b"),
    ("voice_quality", r"\byell(?:ing|ed|s)?\b"),
    ("voice_quality", r"\bsaid softly\b"),
    ("speech_mode", r"\bVoiP|voice phone|conference call|translator|translation software\b"),
    ("nonhuman_speaker", r"\bartificial intelligence sounds\b"),
]

# Nationality/language words that constrain accent when they co-occur with a cue.
LANGUAGE_HINTS = [
    "Russian", "German", "French", "Dutch", "Italian", "Spanish", "Japanese",
    "Chinese", "American", "British", "English", "Scottish", "Chechen",
    "Parisian",
]

# "<Adj> accent" adjectives that name a language without repeating the LANG word.
# Instance: S161 "Her accent is noticeably Parisian" — blocking French cue.
ACCENT_ADJECTIVE_TO_LANG = {
    "parisian": "French",
    "russian": "Russian",
    "german": "German",
    "french": "French",
    "dutch": "Dutch",
    "italian": "Italian",
    "spanish": "Spanish",
    "japanese": "Japanese",
    "chinese": "Chinese",
    "american": "American",
    "british": "British",
    "scottish": "Scottish",
    "chechen": "Chechen",
    "gravelly": None,  # timbre; region follows multi-word map
}

# Multi-word accent phrases → language constraint (blocking).
ACCENT_PHRASE_TO_LANG = {
    "east coast": "American",
    "east-coast": "American",
    "west coast": "American",
    "new york": "American",
    "new england": "American",
    "southern": "American",
    "midwestern": "American",
}


def load_units(path: Path) -> list[dict]:
    return list(yaml.safe_load(path.read_text())["units"])


def languages_for_text(text: str) -> list[str]:
    langs = [l for l in LANGUAGE_HINTS if re.search(rf"\b{l}\b", text)]
    # Normalize demonyms that are not language names for casting.
    if "Parisian" in langs:
        langs = [("French" if x == "Parisian" else x) for x in langs]
    low = text.lower()
    for phrase, lang in ACCENT_PHRASE_TO_LANG.items():
        if phrase in low and lang not in langs:
            langs.append(lang)
    m = re.search(r"\b(\w+)\s+accent\b", text, re.I)
    if m:
        mapped = ACCENT_ADJECTIVE_TO_LANG.get(m.group(1).lower())
        if mapped and mapped not in langs:
            langs.append(mapped)
    # Deduplicate preserving order
    out: list[str] = []
    for l in langs:
        if l not in out:
            out.append(l)
    return out


def harvest(units: list[dict]) -> list[dict]:
    cues: list[dict] = []
    for n, u in enumerate(units, 1):
        text = (u.get("text") or "").strip()
        if not text:
            continue
        for trait, pat in CUE_PATTERNS:
            if not re.search(pat, text, re.I):
                continue
            langs = languages_for_text(text)
            cue = {
                "trait": trait,
                "unit_n": n,
                "unit_id": u["id"],
                "bucket": u["bucket"],
                "languages": langs,
                "quote": text[:300],
            }
            if not any(
                c["unit_n"] == n and c["trait"] == trait for c in cues
            ):
                cues.append(cue)
    return cues


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--buckets", type=Path, default=DEFAULT_BUCKETS)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    buckets_path = args.buckets if args.buckets.is_absolute() else ROOT / args.buckets
    units = load_units(buckets_path)
    cues = harvest(units)
    # Blocking: every accent cue (incl. trait-only) + voice_quality cues.
    # speech_mode / nonhuman_speaker stay advisory (other_cues) — they often
    # appear inside dialog text and are not separate casting constraints.
    accent_cues = [c for c in cues if c["trait"] == "accent"]
    trait_cues = [c for c in cues if c["trait"] == "voice_quality"]
    other_cues = [
        c for c in cues if c["trait"] not in {"accent", "voice_quality"}
    ]

    try:
        source_rel = str(buckets_path.resolve().relative_to(ROOT))
    except ValueError:
        source_rel = str(buckets_path)

    doc = {
        "source": source_rel,
        "policy": (
            "Every accent_cue and voice_quality trait_cue MUST be acknowledged "
            "in the cast file (acknowledges_cues). Language-mapped accents also "
            "require an expressible voice. other_cues are advisory."
        ),
        "accent_cues": accent_cues,
        "trait_cues": trait_cues,
        "other_cues": other_cues,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=100))
    print(f"wrote {args.out}")
    print(f"accent cues (blocking): {len(accent_cues)}")
    for c in accent_cues:
        print(f"  S{c['unit_n']} {c['languages']}: {c['quote'][:90]}")
    print(f"voice_quality cues (blocking): {len(trait_cues)}")
    for c in trait_cues:
        print(f"  S{c['unit_n']}: {c['quote'][:90]}")
    print(f"other cues: {len(doc['other_cues'])}")


if __name__ == "__main__":
    main()
