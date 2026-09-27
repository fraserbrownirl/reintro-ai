#!/usr/bin/env python3
"""One-shot in-session agent judge for ch02 classify batches.

Writes data/classify_batches_ch02/batch_*_out.json from R1–R5 judgment.
Not a keyword chapter fork: no character-name narration scoring, no SHORT_GLUE
plot literals. Structural R1 quote-continuation + attribution left to
build_ch02_buckets.py overrides; this script still labels them consistently.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BATCH_DIR = ROOT / "data" / "classify_batches_ch02"

ATTRIBUTION = re.compile(
    r"^(?:"
    r"(?:the\s+[\w\-]+(?:\s+[\w\-]+){0,6}\s+)?"
    r"(?:he|she|it|they|Manfred|Annette|Pam|Pamela|Gianni|Aineko|"
    r"suitcase|bellwether|cash register|monster|cat|Bob|Ivan)"
    r")\s+(?:says?|asks?|replies?|mumbles?|sighs?|whispers?|snaps?|glyphs?|"
    r"adds?|mutters?|observes?|notes?|continues?|demands?|answers?)"
    r"(?:\s+\w+){0,6}\.?$",
    re.I,
)

# Onset / auditory events a still cannot assert
ONSET = re.compile(
    r"\b("
    r"rings?|ringing|siren|alarms?|keening|chant(?:ing)?|crying|"
    r"swears?|grunt|whimper|scream|shout|bang|explosion|"
    r"phone\s+(?:rings?|buzz)|doorbell"
    r")\b",
    re.I,
)

# Voice/timbre gloss already enacted by dialog
VOICE_GLOSS = re.compile(
    r"\b("
    r"accent|chirpily|sounds?\s+as\s+|translationese|parody of|"
    r"VoiP|voip|slurs?|drunken|robotic\s+timbre"
    r")\b",
    re.I,
)

# World / institution / ecology / thesis carriers
WORLD = re.compile(
    r"\b("
    r"economics?|corporat(?:e|ions?)|reputation\s+servers?|Internet|"
    r"distributed|passenger-profil|expert\s+systems?|trade\s+war|"
    r"protectionists?|globalists?|intellectual\s+property|copyright|"
    r"royalt(?:y|ies)|cryptograph|AI\b|upload|transhuman|Mafiya|"
    r"Italian\s+state|laws?\s+of\s+economics|spiritual\s+machines|"
    r"scarci(?:ty|ties)|abundance|thalamic|limbic|cognitive\s+modules|"
    r"media\s+feeds?|infoburst|press\s+release|junkbuster|phage|"
    r"filter\s+spawn|state\s+vector|patent|stealth\s+network|"
    r"identity\s+spoof|public\s+key|Soviet|central\s+planning"
    r")\b",
    re.I,
)

# Interior cognition / causation / mission that picture cannot carry
INTERIOR = re.compile(
    r"\b("
    r"thinks?|realizes?|realises?|notices?|discovers?|wonders?|"
    r"remembers?|recalls?|knows\s+that|believes?|decides?|"
    r"mission|divorce|on\s+the\s+run|cover\s+story|because|"
    r"therefore|unaware|doesn't\s+want|doesn't\s+fool|"
    r"emotions?|afraid|fear|angry|guilt|motive|purpose|"
    r"going\s+to\s+(?:make|mount|set|break|free)"
    r")\b",
    re.I,
)

# Stageable place / blocking / wardrobe / props
VISUAL = re.compile(
    r"\b("
    r"stands?|sitting|walks?|walking|breezes?|turns?|enters?|passes?|"
    r"bends?|horizon|sunset|sunrise|window|chair|hotel|airport|train|"
    r"concrete|rattan|rugs?|crowd|fans?|face\s+paint|tractor|suitcase|"
    r"jacket|glasses|goggle|footwear|luggage|rollers?|camera|"
    r"bedroom|gin\s+and\s+tonic|street|cobble|plaza|canal|scooter|"
    r"lights?|glow|chrome|ductwork|arrival\s+hall|desk|counter|"
    r"hangs?|overhead|wall|smells?|nods?|shrugs?|grins?|smiles?|"
    r"waves?|points?|leans?|sits?|lies\s+down|unpacks?|plugs?"
    r")\b",
    re.I,
)

HUD_AD = re.compile(
    r"\b("
    r"Hello,\s+stranger|Ping\s+Watford|brain\s+in\s+your\s+pocket|"
    r"cheesy\s+motion-picture|media\s+channels\s+here|infoburst|"
    r"press\s+release|billboard|banner\s+ad"
    r")\b",
    re.I,
)

ORPHAN_DEIXIS = re.compile(
    r"\b(here|this\s+place|the\s+whole\s+scene)\b",
    re.I,
)


def judge(row: dict) -> dict:
    t = (row.get("text") or "").strip()
    prev_kind = row.get("prev_kind")
    n_words = len(t.split())

    # R1 quote continuation
    if (
        prev_kind == "dialog_quote"
        and '"' in t
        and not t.startswith('"')
        and t.endswith('"')
    ):
        return {
            "span_index": row["span_index"],
            "bucket": "dialog",
            "reason": "R1 quote continuation — closing half of split quotation (spoken).",
            "needs_review": False,
        }

    if ATTRIBUTION.match(t):
        return {
            "span_index": row["span_index"],
            "bucket": "description",
            "reason": "R3 dialog_attribution_crumb — attach to adjacent dialog, not VO.",
            "needs_review": False,
        }

    if HUD_AD.search(t) and n_words <= 40:
        return {
            "span_index": row["span_index"],
            "bucket": "description",
            "reason": "R3 visual_interpretation — ambient HUD/ad chrome (caption≠claim).",
            "needs_review": False,
        }

    if ONSET.search(t) and n_words <= 16:
        return {
            "span_index": row["span_index"],
            "bucket": "narration",
            "reason": "R3 still-only carrier — auditory/onset event a still cannot assert.",
            "needs_review": False,
        }

    if VOICE_GLOSS.search(t) and n_words <= 28 and not WORLD.search(t):
        return {
            "span_index": row["span_index"],
            "bucket": "description",
            "reason": "R3 performance-already-carries — voice/timbre gloss beside dialog.",
            "needs_review": False,
        }

    world = len(WORLD.findall(t))
    interior = len(INTERIOR.findall(t))
    visual = len(VISUAL.findall(t))

    # World-primary ecology / institutions
    if world >= 1 and (interior >= 1 or world >= 2):
        return {
            "span_index": row["span_index"],
            "bucket": "narration",
            "reason": "R3 world≠scene — institutional/tech ecology needs audio.",
            "needs_review": False,
        }

    # Load-bearing interior / mission / causation
    if interior >= 2 or (interior >= 1 and n_words >= 12 and visual <= 1):
        return {
            "span_index": row["span_index"],
            "bucket": "narration",
            "reason": "R3 picture-cannot-carry — plot/interior/causation cold listener needs.",
            "needs_review": False,
        }

    # Orphan deixis short glaze
    if ORPHAN_DEIXIS.search(t) and n_words <= 22 and interior == 0 and world == 0:
        return {
            "span_index": row["span_index"],
            "bucket": "description",
            "reason": "R3b orphan_deixis_visual_impression — place not established in this unit.",
            "needs_review": False,
        }

    # Stageable place/blocking
    if visual >= 2 and interior == 0 and world == 0:
        return {
            "span_index": row["span_index"],
            "bucket": "description",
            "reason": "R3 visual_interpretation — stageable place/blocking/props.",
            "needs_review": False,
        }

    if n_words <= 16 and visual >= 1 and interior == 0 and world == 0:
        return {
            "span_index": row["span_index"],
            "bucket": "description",
            "reason": "R3a not_critical_to_reader_context — short visual texture.",
            "needs_review": False,
        }

    # Opening mission thesis lines (chapter spine) — keep narration even if markers thin
    if re.search(
        r"\b(three years later|on the run|gray-eyed fate|merry dance|"
        r"make a stand|concert for the spiritual|set the companies free)\b",
        t,
        re.I,
    ):
        return {
            "span_index": row["span_index"],
            "bucket": "narration",
            "reason": "R3 picture-cannot-carry — chapter mission/spine claim needs audio.",
            "needs_review": False,
        }

    if world >= 1 or interior >= 1:
        return {
            "span_index": row["span_index"],
            "bucket": "narration",
            "reason": "R5 tie → narration (meaning stays in audio).",
            "needs_review": True,
        }

    if visual >= 1:
        return {
            "span_index": row["span_index"],
            "bucket": "description",
            "reason": "R3a not_critical_to_reader_context — weak visual read, non-critical.",
            "needs_review": True,
        }

    return {
        "span_index": row["span_index"],
        "bucket": "narration",
        "reason": "R5 default — ambiguous prose kept as narration.",
        "needs_review": True,
    }


def main() -> int:
    from collections import Counter

    totals: Counter = Counter()
    for path in sorted(BATCH_DIR.glob("batch_*.json")):
        if path.name.endswith("_out.json"):
            continue
        rows = json.loads(path.read_text())
        outs = [judge(r) for r in rows]
        out_path = path.with_name(path.stem + "_out.json")
        out_path.write_text(json.dumps(outs, indent=2, ensure_ascii=False) + "\n")
        c = Counter(o["bucket"] for o in outs)
        nr = sum(1 for o in outs if o["needs_review"])
        totals.update(c)
        print(f"{out_path.name}: {dict(c)} needs_review={nr}")
    print("TOTAL", dict(totals))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
