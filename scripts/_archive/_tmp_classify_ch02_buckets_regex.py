#!/usr/bin/env python3
"""Agent-authored three-bucket classify for chapter 2 → movie/ch02_buckets_v1.yaml.

Uses segmenter kinds for dialog/scene_break; prose goes through R3/R3a/R3b
heuristics trained on ch01 classes, with R5 default = narration.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]

# Stageable / visual-only texture (description candidates when not world-primary)
VISUAL_MARKERS = re.compile(
    r"\b("
    r"stands?|sitting|walks?|walking|breezes?|turns?|enters?|passes?|bends?|"
    r"smells?|horizon|sunset|sunrise|window|chair|hotel|airport|train|"
    r"concrete|rattan|rugs?|crowd|fans?|face paint|tractor|suitcase|"
    r"jacket|glasses|goggle|footwear|luggage|rollers?|camera|handle|"
    r"bedroom|gin and tonic|concrete cows|Milton Keynes|Rome|Luton|"
    r"Santas?|elves|plush|hangs?|overhead|children|wall|desk|counter|"
    r"battered|scratch|heels|street|cobble|plaza|canal|scooter|"
    r"lights?|glow|chrome|ductwork|arrival hall"
    r")\b",
    re.I,
)

# Load-bearing narration signals (plot / thesis / causation / interior that must be understood)
NARRATION_MARKERS = re.compile(
    r"\b("
    r"because|therefore|mission|divorce|laws of economics|spiritual machines|"
    r"Italian state|set the companies free|on the run|reputation|"
    r"thinks?|realizes?|realises?|notices?|discovers?|wonders?|"
    r"needs? to|must |going to|cover story|trade war|cryptographic|"
    r"Pam|Pamela|Annette|Gianni|Aineko|Macx|"
    r"economics|scarcity|abundance|intellectual property|AI|upload|"
    r"transhuman|Mafiya|copyright|royalty|"
    r"emotions?|messy divorce|blood sacrifice|"
    r"doesn't want|doesn't fool|unaware that|that's okay|"
    r"three years later|gray-eyed fate|merry dance"
    r")\b",
    re.I,
)

WORLD_MARKERS = re.compile(
    r"\b("
    r"corporations?|reputation servers?|Internet|distributed|"
    r"passenger-profiling|expert systems|trade war|protectionists|"
    r"globalists|British Airport Authority|cash register|"
    r"thalamic|limbic|agents?|media feeds?|cognitive modules"
    r")\b",
    re.I,
)

ORPHAN_DEIXIS = re.compile(
    r"\b(here|this place|the whole scene|bandwidth is good here)\b",
    re.I,
)

ONSET_SOUND = re.compile(
    r"\b(rings?|ringing|siren|alarms?|keening|chant|crying for)\b",
    re.I,
)

VOICE_GLOSS = re.compile(
    r"\b(accent|chirpily|sounds? as |translation|VoiP|voip)\b",
    re.I,
)

CAPTIONISH = re.compile(
    r"\b(instant messenger|low-bandwidth|high-sensation|enjoying some)\b",
    re.I,
)

# Ambient ad / HUD chrome (visual_interpretation — do not VO the billboard)
HUD_AD = re.compile(
    r"\b("
    r"Hello, stranger|Ping Watford|brain in your pocket|pleased to think me|"
    r"cheesy motion-picture|media channels here|infoburst|press release"
    r")\b",
    re.I,
)

ATTRIBUTION = re.compile(
    r"^(?:"
    r"(?:the\s+[\w\-]+(?:\s+[\w\-]+){0,4}\s+)?"
    r"(?:he|she|it|they|Manfred|Annette|Pam|Pamela|Gianni|Aineko|"
    r"suitcase|bellwether|cash register|monster|cat)"
    r")\s+(?:says?|asks?|replies?|mumbles?|sighs?|whispers?|snaps?|glyphs?)"
    r"(?:\s+\w+){0,4}\.?$",
    re.I,
)

SHORT_GLUE = re.compile(
    r"^(But that's okay\.?|And it's true\.?|Odd, that\.?|Deal\.?)$",
    re.I,
)


def classify_prose(text: str) -> tuple[str, str, bool]:
    t = text.strip()
    if not t:
        return "description", "Empty prose span.", True

    low = t.lower()
    words = t.split()
    n = len(words)

    if ATTRIBUTION.match(t) or re.fullmatch(
        r"(he|she|it|they|Manfred|Annette|Pam|Pamela|Gianni|Aineko)\s+"
        r"(says?|asks?|replies?|mumbles?|sighs?|whispers?|snaps?)\.?",
        t,
        re.I,
    ):
        return (
            "description",
            "Attribution crumb; attach to adjacent dialog, not spoken.",
            False,
        )

    if SHORT_GLUE.match(t):
        return (
            "description",
            "R3a not_critical_to_reader_context — short glue.",
            False,
        )

    if HUD_AD.search(t) and n <= 40:
        return (
            "description",
            "R3 visual_interpretation — ambient HUD/ad chrome.",
            False,
        )

    if ONSET_SOUND.search(t) and n <= 12:
        return (
            "narration",
            "R3 still-only carrier — auditory/onset event a still cannot assert.",
            False,
        )

    if VOICE_GLOSS.search(t) and n <= 25 and not NARRATION_MARKERS.search(t):
        return (
            "description",
            "R3 performance-already-carries — voice/timbre gloss.",
            False,
        )

    if CAPTIONISH.search(t):
        return (
            "description",
            "R3 caption≠claim — names what picture stages.",
            False,
        )

    world_hits = len(WORLD_MARKERS.findall(t))
    narr_hits = len(NARRATION_MARKERS.findall(t))
    vis_hits = len(VISUAL_MARKERS.findall(t))

    # World-primary tech/institution ecology
    if world_hits >= 2 and narr_hits >= 1:
        return (
            "narration",
            "R3 world≠scene — institutional/tech ecology needs audio.",
            False,
        )

    # Strong narration signals
    if narr_hits >= 2:
        return (
            "narration",
            "R3 picture-cannot-carry — plot/thesis/interior/causation.",
            False,
        )

    # Short orphan deixis without place established in the unit itself
    if ORPHAN_DEIXIS.search(t) and n <= 20 and vis_hits == 0 and narr_hits == 0:
        return (
            "description",
            "R3b orphan_deixis_visual_impression.",
            False,
        )

    # Pure stageable blocking / place / props with no narration markers
    if vis_hits >= 2 and narr_hits == 0 and world_hits <= 1:
        return (
            "description",
            "R3 visual_interpretation — stageable place/blocking/props.",
            False,
        )

    # Short sensory/place glaze
    if n <= 18 and vis_hits >= 1 and narr_hits == 0:
        return (
            "description",
            "R3a not_critical_to_reader_context — short visual texture.",
            False,
        )

    # Mixed / ambiguous → R5 narration
    if narr_hits >= 1 or world_hits >= 1:
        return (
            "narration",
            "R5 tie → narration (meaning stays in audio).",
            narr_hits == 0,
        )

    if vis_hits >= 1:
        return (
            "description",
            "R3 visual_interpretation — weak visual read, non-critical.",
            True,
        )

    return (
        "narration",
        "R5 default — ambiguous prose kept as narration.",
        True,
    )


def main() -> int:
    seg = json.loads((ROOT / "data" / "ch02_segments.json").read_text())
    spans = seg["spans"]
    meta = seg["meta"]

    units = []
    for i, sp in enumerate(spans):
        if sp["kind"] == "dialog_quote":
            bucket, reason, needs_review = "dialog", "R1 in-world quoted speech.", False
        elif sp["kind"] == "scene_break":
            bucket, reason, needs_review = (
                "description",
                "R2 typographic scene break; structural, never spoken.",
                False,
            )
        else:
            bucket, reason, needs_review = classify_prose(sp["text"])
        units.append(
            {
                "id": f"ch02_u{i+1:04d}",
                "source_lines": [sp["source_line"], sp["source_line"]],
                "bucket": bucket,
                "text": sp["text"],
                "reason": reason,
                "needs_review": needs_review,
            }
        )

    words: Counter = Counter()
    for u in units:
        words[u["bucket"]] += len(u["text"].split())

    doc = {
        "movie_id": "accelerando5_ch02_source_script",
        "version": "a5_ch02_v1",
        "extractor": "agent",
        "model": "cursor-agent-session",
        "source": {
            "path": "source/accelerando.txt",
            "line_start": meta["line_start"],
            "line_end": meta["line_end"],
            "sha256": meta["sha256"],
        },
        "bucket_model": {
            "dialog": "In-world character speech. Audio.",
            "narration": "Narrator VO — primary carrier. Audio.",
            "description": "Visual-only / non-spoken texture. Never audio.",
        },
        "stats": {
            "units": dict(Counter(u["bucket"] for u in units)),
            "words": dict(words),
            "needs_review": sum(1 for u in units if u.get("needs_review")),
        },
        "units": units,
    }
    out = ROOT / "movie" / "ch02_buckets_v1.yaml"
    out.write_text(yaml.dump(doc, sort_keys=False, allow_unicode=True, width=120))
    print(f"wrote {out.relative_to(ROOT)} units={len(units)} stats={doc['stats']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
