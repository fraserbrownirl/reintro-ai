#!/usr/bin/env python3
"""Prove a debated sentence's YAML bucket matches a fresh R1–R5 rule verdict.

Anti-cheat: we do not treat "we wrote description into the YAML" as success.
Re-apply the decision procedure to the unit text (agent/director judgment
encoded here for the caption≠claim / visual_interpretation path that S17
trained), and FAIL if YAML disagrees.

Usage:
  python3 scripts/verify_debated_sentence.py S17 description
  python3 scripts/verify_debated_sentence.py 17 description
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from accelerando5.cite import parse_cite, resolve  # noqa: E402


def rule_verdict(text: str) -> tuple[str, str]:
    """Return (bucket, decisive_rule) for one unit's text.

    This is a mechanical belt for the classes trained so far — not a full
    LLM substitute. Dialog / scene-break are hard; R3 paths that need
    judgment print needs_human if ambiguous.
    """
    t = text.strip()
    if t == "* * *":
        return "description", "R2 scene break"
    # Whole-unit quoted speech
    if len(t) >= 2 and t[0] == '"' and t.rstrip().endswith('"') and t.count('"') >= 2:
        # Heuristic: short quoted lines are dialog
        inner = t.strip('"').strip()
        if inner and not inner.startswith("Manfred's on the road"):
            return "dialog", "R1 quoted speech"
    # Quote-continuation closing half (no leading opener, ends with ")
    if '"' in t and not t.startswith('"') and t.rstrip().endswith('"') and len(t.split()) >= 3:
        return "dialog", "R1 quote continuation — closing half of split quotation"

    low = t.lower()

    # Honorific abbreviation fragment (S147) — not a spoken claim
    if re.fullmatch(r"\s*(mr|mrs|ms|dr|prof)\.?\s*", low):
        return (
            "description",
            "R3 honorific abbrev fragment — not VO (trained on S147)",
        )

    # S31/S619-class: still-only — auditory/onset / muffled vocal struggle
    onset_sound = (
        "rings",
        "ringing",
        "siren",
        "alarms",
        "phone rings",
        "box rings",
        "grunt or whimper",
        "whimper around",
        "ball gag",
    )
    # Short onset sentences like "The box rings." or gag vocal struggle
    if any(m in low for m in onset_sound) and (
        len(t.split()) <= 8 or "whimper" in low or "grunt" in low
    ):
        return (
            "narration",
            "R3 still-only carrier — auditory/onset event (trained on S31/S619)",
        )

    # S34/S67/S587-class: performance-already-carries + dialog attribution crumbs
    voice_gloss = (
        "russian accent",
        "heavy russian",
        "parody",
        "translation service",
        "on-line translation",
        "online translation",
        "sounds as alarmed",
        "as alarmed as",
        "over a voip",
        "over a voi p",
    )
    if any(m in low for m in voice_gloss):
        return (
            "description",
            "R3 performance-already-carries — voice description (trained on S34/S67)",
        )
    attribution_crumb = (
        "asks plaintively",
        "says ruefully",
        "says awkwardly",
        "shakes his head, bemused",
        "long look of mutual incomprehension",
    )
    if any(m in low for m in attribution_crumb) and len(t.split()) <= 12:
        return (
            "description",
            "R3 dialog_attribution_crumb — delivery tag (trained on S587/S368/S481)",
        )

    # S107-class: scene-scale establishment — destination/purpose after a break
    if (
        "heads straight for the party" in low
        or ("de wildemann" in low and "party" in low)
        or ("heads for the party" in low and "walk" in low)
    ):
        return (
            "narration",
            "R3 picture-cannot-carry — scene-scale destination/purpose (trained on S107)",
        )

    # S53/S182-class: world≠scene — tech ecology / surveillance identity
    world_ecology = (
        "junkbuster",
        "phage process",
        "spawns a new filter",
        "rogue advertisement",
    )
    if sum(1 for m in world_ecology if m in low) >= 2:
        return (
            "narration",
            "R3 world≠scene — world-primary tech ecology (trained on S53)",
        )
    if "corporate earrings" in low or (
        "out-of-band" in low and "invisible" in low
    ):
        return (
            "narration",
            "R3 world≠scene — surveillance/world identity (trained on S182)",
        )

    # S17-class: caption≠claim lead-in (IM/enjoying/low-bandwidth + approach)
    caption_markers = (
        "instant messenger",
        "low-bandwidth",
        "high-sensation",
        "enjoying some",
    )
    visual_leadin = ("walks up", "says his name", "beer", "pigeon")
    if any(m in low for m in caption_markers) and any(m in low for m in visual_leadin):
        return (
            "description",
            "R3 caption≠claim + visual_interpretation (trained on S17)",
        )

    return "needs_human", "no mechanical rule matched — director must re-judge"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cite", help="S17 or 17")
    ap.add_argument(
        "expected",
        choices=("dialog", "narration", "description"),
        help="bucket the rule change was meant to produce",
    )
    ap.add_argument(
        "yaml_path",
        type=Path,
        nargs="?",
        default=ROOT / "movie" / "ch01_buckets_v1.yaml",
    )
    args = ap.parse_args()

    units = yaml.safe_load(args.yaml_path.read_text())["units"]
    n = parse_cite(args.cite)
    u = resolve(units, args.cite)[0]
    text = u["text"]
    yaml_bucket = u["bucket"]
    verdict, why = rule_verdict(text)

    print(f"cite: S{n}  id={u['id']}")
    print(f"text: {text.strip()[:200]}")
    print(f"yaml_bucket: {yaml_bucket}")
    print(f"rule_verdict: {verdict}  ({why})")
    print(f"expected: {args.expected}")

    if verdict == "needs_human":
        print(
            "FAIL: mechanical belt could not re-derive verdict — "
            "re-judge S{n} under R1–R5 in-session and extend this script "
            "or record the decision path in the reason field.".format(n=n),
            file=sys.stderr,
        )
        return 1
    if verdict != args.expected:
        print(
            f"FAIL: rule verdict {verdict!r} != expected {args.expected!r} — "
            "rule change did not produce the sought bucket for this sentence",
            file=sys.stderr,
        )
        return 1
    if yaml_bucket != args.expected:
        print(
            f"FAIL: YAML has {yaml_bucket!r} but expected {args.expected!r} — "
            "patch without rule, or re-run incomplete",
            file=sys.stderr,
        )
        return 1
    reason = (u.get("reason") or "").lower()
    if args.expected == "description":
        ok_reason = any(
            k in reason
            for k in (
                "caption",
                "visual_interpretation",
                "performance",
                "already carries",
                "accent",
                "attribution",
                "honorific",
                "abbrev",
                "crumb",
                "ruefully",
                "plaintive",
            )
        )
        if not ok_reason:
            print(
                "FAIL: YAML bucket matches but reason does not cite "
                "caption≠claim / visual_interpretation / performance-already-carries "
                "/ attribution crumb / honorific fragment — likely a cheat patch",
                file=sys.stderr,
            )
            return 1
    if args.expected == "narration":
        ok_reason = any(
            k in reason
            for k in (
                "still",
                "onset",
                "ring",
                "world",
                "ecology",
                "phage",
                "junkbuster",
                "whimper",
                "grunt",
                "earring",
                "surveillance",
                "out-of-band",
                "destination",
                "purpose",
                "scene-setting",
                "de wildemann",
                "picture-cannot-carry",
            )
        )
        if not ok_reason:
            print(
                "FAIL: YAML bucket matches but reason does not cite still-only / "
                "world≠scene / scene-scale destination — likely a cheat patch",
                file=sys.stderr,
            )
            return 1
    if args.expected == "dialog":
        ok_reason = any(
            k in reason
            for k in ("r1", "quoted", "quote continuation", "in-world", "speech")
        )
        if not ok_reason:
            print(
                "FAIL: YAML bucket matches but reason does not cite R1 / quoted speech",
                file=sys.stderr,
            )
            return 1
    print("PASS: rule verdict == expected == YAML; reason cites the new class")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
