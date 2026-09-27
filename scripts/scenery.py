#!/usr/bin/env python3
"""Narration-scenery harvest contract: spoken prose that may author a picture.

The defect this exists to prevent: harvest only ever read `description` units, so
the picture inventory was built from whatever classification left over after the
spoken buckets took their share — stage directions, crumbs, and attribution
fragments. Meanwhile the richest visual writing in the book is *narrated*: the
empty warehouse next door packing pallets, the concourse, the light on the canal.
Those lines were legal to speak and illegal to picture (R-P10), so the cut had to
park description leftovers under them. Result: uniqueness and framing green, and
a movie that looks starved next to the words it is reading (operator 2026-08-06,
scored sub-5).

So narration may author inventory, under a legitimacy test rather than a keyword
list, because "which narration is scenery" is judgment:

  T1 photographable   — the phrase names something a camera could be pointed at:
                        place, structure, light, weather, crowd, vehicle, a prop
                        in a state, a body in a location. Not a topic, not a
                        state of the world, not an argument.
  T2 literal          — the noun is doing literal work in the sentence, not
                        serving a figure of speech. "Stalinist lines of control
                        chaining it to the cash register" has concrete nouns
                        inside a metaphor; staging it is D17 / audit class 28.
  T3 scene member     — the phrase belongs to the scene we are in (feeds its
                        anchor and derivations), or it names a NEW place, which
                        needs its own scene lock card, not a derivation.

Each judged unit records its three answers and the phrase it stages. The phrase
must be a literal substring of the spoken sentence (R-P3), which is what pins the
picture to the words — and, because the plate's source unit IS the unit being
spoken, the picture arrives on its own line instead of needing a D12 defense.

`WATCHLIST` never decides anything. It flags phrasing that is usually figurative
so the judge has to write down why this instance is literal; a hit with no
recorded defense is the failure, not the hit itself.
"""

from __future__ import annotations

import re
from thresholds import threshold

SCENERY_KIND = "narration_scenery"

TESTS = ("photographable", "literal", "scene_member")

TEST_PROMPTS = {
    "photographable": (
        "Could a camera be pointed at this? Name the place / structure / light / "
        "crowd / prop-in-state / body-in-location it would frame."
    ),
    "literal": (
        "Is the noun doing literal work, or serving a figure of speech? Idiom, "
        "finance slang, market abstraction and internal sensation are D17 — "
        "those lines hold place, they do not author a picture."
    ),
    "scene_member": (
        "Does this belong to the scene already locked (feeds its anchor), or "
        "does it name a NEW place that needs its own lock card?"
    ),
}

# Phrasing that is figurative often enough that staging it needs an argument.
# A hit forces `figurative_defense` on the judged record — it does not reject.
WATCHLIST: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "simile frame",
        re.compile(r"\b(like|as if|as though|kind of|sort of)\b", re.I),
    ),
    (
        "market / finance abstraction",
        re.compile(
            r"\b(market|markets|economy|econom\w+|inflation|deflation|equity|"
            r"derivative|derivatives|hedge|arbitrage|liquidity|bubble|"
            r"pyramid scheme|ponzi|portfolio|valuation|capital|dividend|"
            r"reputation|shares?|stocks?)\b",
            re.I,
        ),
    ),
    (
        "interior sensation / cognition",
        re.compile(
            r"\b(feels?|felt|senses?|sensed|thinks?|thought|wonders?|wondered|"
            r"realiz\w+|remembers?|remembered|imagines?|believes?|knows?|"
            r"decides?|intends?|figures? out|guts?|mind|memory)\b",
            re.I,
        ),
    ),
    (
        "abstraction / period thesis",
        re.compile(
            r"\b(fate|destiny|soul|singularity|zeitgeist|paradigm|history|"
            r"future|progress|law of|laws of|era|age of|sign of the times|"
            r"reality|netspace|cyberspace|meme|memes|ideology|politics)\b",
            re.I,
        ),
    ),
    (
        "software / distributed abstraction",
        re.compile(
            r"\b(agents?|cloud|software|algorithm\w*|network|bandwidth|protocol|"
            r"cpu cycles|processes|daemons?|metacortex)\b",
            re.I,
        ),
    ),
)

# A staged phrase shorter than this cannot carry a composed image on its own.
MIN_PHRASE_WORDS = threshold("phrase.min_words")


def watchlist_hits(phrase: str) -> list[str]:
    """Labels of watchlist patterns present in a staged phrase."""
    return [label for label, rx in WATCHLIST if rx.search(phrase or "")]


def normalize(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def phrase_is_literal(unit_text: str, phrase: str) -> bool:
    """R-P3: the staged phrase must be quoted from the spoken sentence."""
    if not phrase:
        return False
    return phrase in unit_text or normalize(phrase) in normalize(unit_text)


def record_defects(rec: dict, units: list[dict]) -> list[str]:
    """Why a judged scenery record is not usable, or [] when it stands.

    Schema of one record (agent-authored, one per harvested narration unit):

        n: 175
        stages_phrase: "The robotized warehouse next door is ... packing pallets"
        scene: sc_151_182
        tests:
          photographable: "loading bay, pallet stacks, conveyor, sodium light"
          literal: "warehouse and pallets are literally present"
          scene_member: "same industrial estate as the anchor"
        why: "the words name the busiest thing in frame; picture earns the line"
        figurative_defense: "…"      # required only when the watchlist hits
    """
    out: list[str] = []
    n = rec.get("n")
    if not isinstance(n, int) or not (1 <= n <= len(units)):
        return [f"record has no valid unit number (n={n!r})"]
    unit = units[n - 1]
    bucket = unit.get("bucket")
    if bucket not in ("narration", "dialog"):
        out.append(
            f"S{n}: bucket is {bucket!r} — scenery harvest is for SPOKEN units; "
            f"description units are the ordinary R-P1 harvest"
        )
    phrase = rec.get("stages_phrase") or ""
    if not phrase_is_literal(unit.get("text") or "", phrase):
        out.append(
            f"S{n}: stages_phrase is not a literal substring of the spoken "
            f"sentence (R-P3) — quote the words the picture stages, do not "
            f"paraphrase them"
        )
    if len(normalize(phrase).split()) < MIN_PHRASE_WORDS:
        out.append(
            f"S{n}: staged phrase {phrase!r} is too thin to compose from "
            f"(<{MIN_PHRASE_WORDS} words)"
        )
    missing = [t for t in TESTS if not str((rec.get("tests") or {}).get(t) or "").strip()]
    if missing:
        out.append(
            f"S{n}: stageability test(s) {', '.join(missing)} unanswered — "
            f"scenery legitimacy is judged per line and written down, never "
            f"inferred from keywords"
        )
    if not str(rec.get("why") or "").strip():
        out.append(f"S{n}: no `why` — a picture without an intention is not a shot (D6)")
    hits = watchlist_hits(phrase)
    if hits and not str(rec.get("figurative_defense") or "").strip():
        out.append(
            f"S{n}: staged phrase reads as {', '.join(hits)} — either it is D17 "
            f"figurative VO (hold place, harvest nothing) or you must record a "
            f"`figurative_defense` saying what is literally in frame"
        )
    if not str(rec.get("scene") or "").strip():
        out.append(f"S{n}: no `scene` — every image belongs to a locked scene (R-P8)")
    return out


def sheet_text(chapter: int, batch: int, items: list[dict]) -> str:
    """Judge sheet for one batch of spoken units — the provenance artifact.

    Committed alongside the judged output, same discipline as the classification
    batch sheets: it is the evidence that scenery was *judged* line by line and
    not swept up by a pattern match.
    """
    head = [
        f"# ch{chapter:02d} narration-scenery harvest — batch {batch}",
        "",
        "For each spoken unit below decide whether it authors a picture.",
        "Most do not: keep the bar at 'a camera could be pointed at this'.",
        "",
    ]
    for t in TESTS:
        head.append(f"  {t}: {TEST_PROMPTS[t]}")
    head += [
        "",
        "Answer in YAML per harvested unit (skip the rest, silence = not stageable):",
        "",
        "  - n: <S number>",
        "    stages_phrase: \"<literal substring of the sentence>\"",
        "    scene: <scene lock id>",
        "    tests: {photographable: \"…\", literal: \"…\", scene_member: \"…\"}",
        "    why: \"<intention — what the picture does for this line>\"",
        "",
        "-" * 72,
        "",
    ]
    body = []
    for it in items:
        body.append(f"S{it['n']} [{it['bucket']}] {normalize(it['text'])}")
        body.append("")
    return "\n".join(head + body)


SCENERY_BRIEF = (
    "This is narrated scenery: the picture stages what the sentence describes "
    "while the narrator speaks it. Stage only what the quoted words name, in the "
    "locked scene's place and light. No text on screen, no diagram, no "
    "illustration of an idea — if the words name no photographable thing, this "
    "plate should not exist."
)
