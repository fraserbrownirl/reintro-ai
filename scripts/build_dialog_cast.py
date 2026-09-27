#!/usr/bin/env python3
"""Derive dialog speaker ids from attribution neighbors + conversation state.

Writes/merges into data/dialog_cast.yaml by_unit_id. Parameterized by chapter.

Usage:
  python3 scripts/build_dialog_cast.py --chapter 4
"""

from __future__ import annotations

import argparse
import re
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]

NAME_TO_SPEAKER: dict[str, str] = {
    "amber": "amber",
    "pierre": "pierre",
    "pee": "pierre",
    "lilly": "lilly",
    "kas": "kas",
    "ang": "su_ang",
    "su ang": "su_ang",
    "monica": "monica",
    "bob": "monica",
    "franklin": "monica",
    "sadeq": "sadeq",
    "boris": "boris",
    "donna": "donna",
    "glashwiecz": "glashwiecz",
    "annette": "annette",
    "auntie 'nette": "annette",
    "tante annette": "annette",
    "manny": "manfred",
    "manfred": "manfred",
    "daddy": "manfred",
    "dad": "manfred",
    "mom": "pamela",
    "momma": "pamela",
    "mother": "pamela",
    "pamela": "pamela",
    "pam": "pamela",
    "aineko": "aineko",
    "the cat": "aineko",
    "barney": "barney",
    "oscar": "oscar",
    "bayes": "dr_bayes",
    "dr. bayes": "dr_bayes",
    "lobster": "lobster",
    "lobster number": "lobster",
}

# Name within this many chars of a speech verb → attribution.
ATTR_WINDOW = 48
SPEECH_VERB = re.compile(
    r"\b(says?|asks?|replies?|whines?|mutters?|shouts?|announces?|sighs?|"
    r"jeers?|promises?|whispers?|snaps?|croons?|tells?|demands?|recites?|"
    r"mumbles?)\b",
    re.I,
)
NAME_RE = re.compile(
    r"\b("
    r"Su\s+Ang|Auntie\s+'Nette|Tante\s+Annette|Dr\.?\s+Bayes|"
    r"Lobster\s+Number|the\s+cat|Monica/?Bob|"
    r"Amber|Pierre|Pee|Lilly|Kas|Ang|Monica|Bob|Franklin|Sadeq|"
    r"Boris|Donna|Glashwiecz|Lobster|"
    r"Annette|Manny|Manfred|Daddy|Dad|Momma|Mom|Mother|Pamela|Pam|"
    r"Aineko|Barney|Oscar|Bayes"
    r")\b",
    re.I,
)


def normalize_name(raw: str) -> str | None:
    key = re.sub(r"\s+", " ", raw.strip().lower()).replace("monica/bob", "monica")
    return NAME_TO_SPEAKER.get(key)


def attribution_speaker(text: str) -> str | None:
    """Speaker only when a name sits near a speech verb (or Monica/Bob / croons)."""
    t = text or ""
    low = t.lower()
    if "monica/bob" in low:
        return "monica"
    if re.search(r"\bit croons\b", low) or re.search(r"\bcroons in\b", low):
        return "barney"
    if re.search(r"\bthe cat\b", low) and (
        SPEECH_VERB.search(t) or "winks" in low or "fakes" in low or "accent" in low
    ):
        return "aineko"
    if re.search(r"\bit winks\b", low) or re.search(r"\bfakes an exaggerated french", low):
        return "aineko"

    for m in SPEECH_VERB.finditer(t):
        start = max(0, m.start() - ATTR_WINDOW)
        end = min(len(t), m.end() + ATTR_WINDOW)
        window = t[start:end]
        names = []
        for nm in NAME_RE.finditer(window):
            sp = normalize_name(nm.group(1))
            if sp and sp not in names:
                names.append(sp)
        if names:
            return names[0]
        # Pronoun crumb: "she mutters/announces/shouts" → amber (Halo POV).
        pre = t[max(0, m.start() - 12) : m.start()].lower()
        if re.search(r"\bshe\s+$", pre) or pre.strip().endswith("she"):
            return "amber"
        if re.search(r"\bhe\s+$", pre) or pre.strip().endswith("he"):
            return None  # resolve via ping-pong / prev male
    return None


def speaker_from_quote(text: str) -> str | None:
    low = (text or "").lower()
    if "this is imperial traffic control" in low:
        return "imperial_traffic"
    if "bravo one one to traffic" in low:
        return "sadeq"
    if "bravo one one, stand by" in low:
        return "imperial_traffic"
    if "assigned you a landing slot" in low:
        return "imperial_traffic"
    if "kurs docking target support" in low:
        return "imperial_traffic"
    if "control, all in order" in low:
        return "sadeq"
    return None


def assign_chapter(units: list[dict]) -> dict[str, str]:
    out: dict[str, str] = {}
    prev_speaker: str | None = None
    other: str | None = None
    for i, u in enumerate(units):
        if u["bucket"] != "dialog":
            if "* * *" in (u.get("text") or ""):
                prev_speaker = None
                other = None
            continue

        stripped = (u.get("text") or "").strip()
        opens = stripped.startswith('"')
        prev_u = units[i - 1] if i else None
        next_u = units[i + 1] if i + 1 < len(units) else None

        speaker = speaker_from_quote(stripped)

        # Prefer FOLLOWING attribution ("…," she mutters / Pierre whines).
        if speaker is None and next_u and next_u["bucket"] != "dialog":
            speaker = attribution_speaker(next_u.get("text") or "")

        # Consecutive dialog lines with no intervening prose → same speaker.
        if speaker is None and next_u and next_u["bucket"] == "dialog" and prev_speaker:
            # Unless we're looking at a reply after the other party's line that
            # already closed — still same-speaker for double-beat monologue.
            if prev_u and prev_u["bucket"] == "dialog":
                speaker = prev_speaker

        # Lead-in only from previous (croons / fakes accent / Sarcastically:).
        if speaker is None and prev_u and prev_u["bucket"] != "dialog":
            lead = prev_u.get("text") or ""
            low = lead.lower()
            if (
                "croons" in low
                or "fakes an exaggerated" in low
                or "winks at her" in low
                or "monica/bob" in low
                or re.search(r"sarcastically\s*:$", low.strip())
                or re.search(r"\basks?\s*$", low.strip())
                or re.search(r"\bsays?\s*$", low.strip())
            ):
                speaker = attribution_speaker(lead)

        # After a scene break, second unlabeled speaker defaults to Amber.
        if speaker is None and opens and prev_speaker and not other:
            if prev_speaker != "amber":
                speaker = "amber"
            else:
                speaker = prev_speaker

        if (
            speaker is None
            and prev_speaker == "monica"
            and prev_u
            and prev_u["bucket"] != "dialog"
            and "accent" in (prev_u.get("text") or "").lower()
        ):
            speaker = "monica"

        if (
            speaker is None
            and prev_speaker == "aineko"
            and prev_u
            and prev_u["bucket"] != "dialog"
            and any(
                k in (prev_u.get("text") or "").lower()
                for k in ("accent", "cat", "mumbles", "winks", "recites")
            )
        ):
            speaker = "aineko"

        if speaker is None and prev_speaker and not opens:
            speaker = prev_speaker

        if speaker is None and opens and prev_speaker and other:
            speaker = other

        if speaker is None and prev_speaker:
            speaker = prev_speaker

        if speaker is None:
            speaker = "amber"

        if prev_speaker and speaker != prev_speaker:
            other = prev_speaker
        out[u["id"]] = speaker
        prev_speaker = speaker
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", type=int, required=True)
    ap.add_argument("--buckets", type=Path, default=None)
    ap.add_argument("--cast", type=Path, default=ROOT / "data" / "dialog_cast.yaml")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    buckets = args.buckets or (
        ROOT / "movie" / f"ch{args.chapter:02d}_buckets_v1.yaml"
    )
    units = yaml.safe_load(buckets.read_text())["units"]
    derived = assign_chapter(units)

    cast = yaml.safe_load(args.cast.read_text()) if args.cast.is_file() else {}
    by_id = dict(cast.get("by_unit_id") or {})
    prefix = f"ch{args.chapter:02d}_"
    for k in list(by_id):
        if k.startswith(prefix):
            del by_id[k]
    by_id.update(derived)

    notes = cast.get("notes") or ""
    tag = f"ch{args.chapter:02d}_v1 attribution+scene heuristic cast"
    if tag not in notes:
        notes = (notes.rstrip() + " " + tag).strip()

    if args.dry_run:
        print(Counter(derived.values()))
        print(f"would write {len(derived)} {prefix}* entries")
        return

    args.cast.write_text(
        yaml.safe_dump(
            {"notes": notes, "by_unit_id": by_id},
            sort_keys=False,
            allow_unicode=True,
            width=100,
        )
    )
    print(f"wrote {args.cast} (+{len(derived)} {prefix}*)")
    print(Counter(derived.values()))


if __name__ == "__main__":
    main()
