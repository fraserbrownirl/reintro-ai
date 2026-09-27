#!/usr/bin/env python3
"""Harvest character visual traits from a classified script.

Scans all buckets for canon/implied cues, then writes a bible YAML with
agent-authored invented_locked face fills (labeled, versioned).

Usage:
  python3 scripts/harvest_character_bible.py --character manfred_macx
  python3 scripts/harvest_character_bible.py --character annette \\
      --buckets movie/ch03_buckets_v1.yaml
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]

from workroot import add_work_argument, resolve_work  # noqa: E402

# Character profiles: canon harvest patterns + labeled invented locks.
# invented_locked is NOT Stross canon — agent fill, must stay labeled.
CHARACTERS: dict[str, dict[str, Any]] = {
    "manfred_macx": {
        "display_name": "Manfred Macx",
        "ref_key": "manfred",
        "default_buckets": "movie/ch01_buckets_v1.yaml",
        "canon_patterns": [
            ("wardrobe", r"bush jacket|dumb clothing|e-tailor|supercomputing clusters|feral T-shirt|sheds his clothing|grime embedded in his clothing"),
            ("always_on_interface", r"eyeballs powered|glasses|head-up display|HUD|metacortex|sensorium|junkbuster|navigation window|slashdott"),
            ("wearables", r"throat mike|bar-?code|left wrist|PDA|phone glued|Aineko"),
            ("gesture_bearing", r"hands in pockets|massaging his forehead|glances up|sits on a stool|drains his beer|stops dead|taps his left heel|walks on|winces|fingers twitching|bone-weary|naked and vulnerable"),
            ("body_hygiene", r"three days of continuous wear|grime|jet-lag|gym and work out|messy|shower"),
            ("bio_look", r"American heritage|pronoiac|meme-broker|Macx|hippy scrounger|born-again atheist"),
        ],
        "implied_rules": [
            ("not currently gym-fit / desk-travel body", r"ought to find a gym"),
            ("travel-worn continuous-wear look", r"three days of continuous wear|grime embedded"),
            ("American geek exile in European meatspace", r"American heritage|American exiles"),
            ("lives through glasses; face often half-masked by HUD hardware", r"glasses|eyeballs powered|metacortex"),
            ("messiness / jet-lag as default public state", r"jet-lag|messy|bone-weary"),
        ],
        "invented_locked": {
            "provenance": "agent_invented",
            "not_stross_canon": True,
            "age_range": "early-to-mid 30s",
            "face": (
                "lean angular face, light stubble, faintly tired eyes behind slim "
                "AR glasses; intelligent, restless, not conventionally handsome"
            ),
            "hair": "shortish dark brown, slightly unkempt, lived-in rather than styled",
            "skin_tone": "light / Northern-European-American, travel-pale with mild outdoor flush",
            "height_build": (
                "average-tall, soft-lean (not gym-fit); slightly forward head posture "
                "from always reading HUD"
            ),
            "default_expression": "half-present, calculating, mild wry tension",
            "signature_silhouette": (
                "worn bush jacket over made-to-measure dumb clothes; slim AR glasses "
                "always on; left wrist with barcode implant/patch; occasional throat mike"
            ),
        },
    },
    "annette": {
        "display_name": "Annette",
        "ref_key": "annette",
        "default_buckets": "movie/ch03_buckets_v1.yaml",
        "name_gate": r"\bAnnette\b",
        "canon_patterns": [
            ("wardrobe", r"Annette.{0,80}(?:suit|dress|skirt|blouse|jacket|earrings?|corporate)|(?:suit|dress|skirt|blouse|jacket|earrings?).{0,80}Annette"),
            ("always_on_interface", r"Annette.{0,60}(?:implant|exocortex|HUD|glasses|sensorium|ring)|(?:implant|exocortex).{0,60}Annette"),
            ("gesture_bearing", r"Annette.{0,80}(?:leans?|nods?|smiles?|sighs?|strokes?|humming|wiggles?|summons?)|(?:leans?|nods?|smiles?|sighs?).{0,40}Annette"),
            ("bio_look", r"Annette|Arianespace|French|Paris|la Manche|Charles de Gaulle"),
            ("wearables", r"Annette.{0,60}(?:ring|hand glow|optical)|ring on her left hand"),
        ],
        "implied_rules": [
            ("corporate / Arianespace professional presence", r"Arianespace|corporate identity|marketing"),
            ("high-bandwidth optical link with Aineko (ring + eyes)", r"ring on her left hand|spread-spectrum optical"),
            ("Paris / European theatre of operations", r"Paris|Charles de Gaulle|la Manche"),
            ("exocortex / implant analyst", r"exocortex|implant is processing|Annette's implant"),
        ],
        "invented_locked": {
            "provenance": "agent_invented",
            "not_stross_canon": True,
            "age_range": "early-to-mid 30s",
            "face": (
                "sharp intelligent face, composed corporate calm; clear eyes that "
                "read as always half-on an implant channel; French-European features"
            ),
            "hair": "dark blonde to light brown, neat professional cut, shoulder-length or shorter",
            "skin_tone": "light / Northern-European, indoor-office even tone",
            "height_build": "average height, slim-athletic professional build",
            "default_expression": "focused, faintly amused competence; rarely unguarded",
            "signature_silhouette": (
                "tailored European business wear; left-hand data ring that can glow "
                "blue-white for optical mesh; composed Arianespace-era presence"
            ),
        },
    },
    "monica": {
        "display_name": "Monica",
        "ref_key": "monica",
        "default_buckets": "movie/ch03_buckets_v1.yaml",
        "name_gate": r"\bMonica\b",
        "canon_patterns": [
            ("wardrobe", r"Monica|tall (?:blond|blonde)|electric chainsaw|pink bubble wrap|hospital"),
            ("gesture_bearing", r"Monica.{0,60}(?:leans?|enters?|sits?|stares?)|(?:leans?|enters?).{0,40}Monica"),
            ("bio_look", r"tall (?:blond|blonde)|Monica|Franklin Collective"),
        ],
        "implied_rules": [
            ("Franklin Collective body / shared identity", r"Franklin Collective|plugged into Monica"),
            ("tall blond woman first seen with chainsaw / hospital", r"chainsaw|bubble wrap|hospital"),
        ],
        "invented_locked": {
            "provenance": "agent_invented",
            "not_stross_canon": True,
            "age_range": "late 20s to early 30s",
            "face": (
                "striking long face, pale eyes, calm almost clinical affect — "
                "reads as someone whose head may be borrowed"
            ),
            "hair": "tall-frame blond, straight, practical rather than styled",
            "skin_tone": "fair Northern-European",
            "height_build": "noticeably tall, lean athletic",
            "default_expression": "curious detachment; collective calm",
            "signature_silhouette": (
                "tall blond woman; utilitarian clothes; first impression may include "
                "odd props (wrapped power tool) from street-rescue beat"
            ),
        },
    },
    "spring_heeled_jack": {
        "display_name": "Spring-Heeled Jack",
        "ref_key": "spring_heeled_jack",
        "default_buckets": "movie/ch03_buckets_v1.yaml",
        "name_gate": r"Spring-Heeled Jack|\bmugger\b",
        "canon_patterns": [
            ("wardrobe", r"Spring-Heeled|combat boots|Russian army-surplus|motorized|blue fumes"),
            ("gesture_bearing", r"runs blind|fleeing youth|outstretched for balance"),
            ("bio_look", r"Spring-Heeled Jack|hit-and-run amnesia|stolen memories"),
        ],
        "implied_rules": [
            ("motorized combat-boot mugger silhouette", r"combat boots|blue fumes|Spring-Heeled"),
            ("youthful street predator, tourist-crowd cover", r"fleeing youth|tourist crowds"),
        ],
        "invented_locked": {
            "provenance": "agent_invented",
            "not_stross_canon": True,
            "age_range": "late teens to early 20s",
            "face": "lean predatory youth face, sharp cheekbones, hungry eyes, short stubble or clean",
            "hair": "dark, close-cropped or messy under a hood/cap",
            "skin_tone": "olive to light Mediterranean / European street kid",
            "height_build": "wiry, fast, compact runner's build",
            "default_expression": "focused flight; no remorse visible",
            "signature_silhouette": (
                "youth in motion on chunky Russian army-surplus motorized combat boots "
                "trailing blue fumes; outstretched balancing hand clutching loot"
            ),
        },
    },
    "aineko": {
        "display_name": "Aineko",
        "ref_key": "aineko",
        "default_buckets": "movie/ch03_buckets_v1.yaml",
        "name_gate": r"\bAineko\b|\bthe cat\b",
        "canon_patterns": [
            ("bio_look", r"Aineko|robot cat|lashes its tail|bares teeth|stalks away"),
            ("gesture_bearing", r"Aineko.{0,80}|cat.{0,40}(?:hisses?|washes?|stalks?|grins?)"),
            ("always_on_interface", r"Aineko.{0,60}(?:router|ping|optical|glow)"),
        ],
        "implied_rules": [
            ("third-body upgraded robot cat", r"third body|robot cat|hardware upgrade"),
            ("optically meshes with Annette's ring", r"cat's eyes|glow blue-white"),
        ],
        "invented_locked": {
            "provenance": "agent_invented",
            "not_stross_canon": True,
            "age_range": "ageless machine in cat chassis",
            "face": "sleek robotic feline faceplate/fur blend; luminous eyes that can mesh-glow",
            "hair": "short dense synthetic/organic fur, dark with cool sheen",
            "skin_tone": "n/a — furred machine animal",
            "height_build": "domestic-cat scale, slightly too perfect proportions",
            "default_expression": "aloof, calculating; silent grin capability",
            "signature_silhouette": "robot cat at ankle/desk height; tail language; glowing eyes when meshing",
        },
    },
    "amber": {
        "display_name": "Amber Macx",
        "ref_key": "amber",
        "default_buckets": "movie/ch04_buckets_v1.yaml",
        "name_gate": r"\bAmber\b",
        "canon_patterns": [
            (
                "wardrobe",
                r"Amber.{0,100}(?:costume|locker|sleeping bag|velour|posters?)|"
                r"(?:teenager'?s bedroom|implants?|metacortex)",
            ),
            (
                "always_on_interface",
                r"Amber.{0,80}(?:implant|metacortex|viewport|cursors?|HUD)|"
                r"neural implants|quantum-entangled|processor nodes",
            ),
            (
                "gesture_bearing",
                r"Amber.{0,80}(?:yanks?|bounces?|grins?|tosses?|locks?|mutters?)|"
                r"(?:yanks?|bounces?|grins?|tosses?).{0,40}Amber",
            ),
            (
                "bio_look",
                r"Amber|early teens|teenager|orphanage|Ernst Sanger|postindustrialists",
            ),
            ("wearables", r"implants?|metacortex|processor nodes|viewport"),
        ],
        "implied_rules": [
            ("early-teen augmented orphanage spacer", r"early teens|orphanage|Ernst Sanger"),
            ("neural implants / personal metacortex outside skull", r"implants?|metacortex|quantum-entangled"),
            ("messy teen habitat bedroom aesthetic", r"sleeping bag|posters|kawaii|costume locker"),
        ],
        "invented_locked": {
            "provenance": "agent_invented",
            "not_stross_canon": True,
            "age_range": "early teens (~13–15)",
            "face": (
                "sharp clever adolescent face, bright restless eyes, slight smirk default; "
                "not childish-cute — precocious, competitive"
            ),
            "hair": "medium-dark, practical short-to-shoulder space cut, often messy",
            "skin_tone": "light, habitat-pale with occasional free-fall flush",
            "height_build": "adolescent slim, still growing; zero-g bounce in bearing",
            "default_expression": "triumphant focus; early-teen contempt when winning",
            "signature_silhouette": (
                "teen in habitat casuals / costume-locker mix; implant sheen at temples "
                "optional; viewport HUD cursors often in frame with her"
            ),
        },
    },
    "pierre": {
        "display_name": "Pierre",
        "ref_key": "pierre",
        "default_buckets": "movie/ch04_buckets_v1.yaml",
        "name_gate": r"\bPierre\b|\bPee\b",
        "canon_patterns": [
            ("bio_look", r"Pierre|freckled|twelve|twelve-year"),
            ("gesture_bearing", r"Pierre.{0,60}(?:whines?|hunches?|thrusts?)|(?:whines?|hunches?).{0,40}Pierre"),
            ("wardrobe", r"Pierre.{0,60}(?:pockets)|hands deep into his pockets"),
        ],
        "implied_rules": [
            ("younger freckled bet-partner / peer on Sanger", r"freckled|twelve|Pierre"),
            ("nervous when Amber corners him", r"whines|apprehension|hunches"),
        ],
        "invented_locked": {
            "provenance": "agent_invented",
            "not_stross_canon": True,
            "age_range": "about 12",
            "face": "freckled rounder boy face, anxious eyes, not yet teen-sharp",
            "hair": "lighter brown/sandy, short, slightly unkempt",
            "skin_tone": "fair, freckled",
            "height_build": "preteen shorter than Amber, soft-shouldered",
            "default_expression": "wheedling unease; hunched when caught",
            "signature_silhouette": "smaller boy with hands in pockets; habitat casuals",
        },
    },
}

# Alias keys
CHARACTERS["manfred"] = CHARACTERS["manfred_macx"]
CHARACTERS["amber_macx"] = CHARACTERS["amber"]


# What a look is made of, for any character in any script. Applied only inside
# sentences that name the character, so no per-character regex list is needed to
# harvest one: the CHARACTERS entries above are refinements for cast we have
# already studied, not the mechanism. Without this, every new chapter's cast
# needed a hand-written keyword list before it could have a bible at all —
# which is a keyword list standing in for the judgment, and it blocked ch05's
# cast (Boris, Sadeq, Su Ang) outright.
FACETS: tuple[tuple[str, str], ...] = (
    (
        "wardrobe",
        r"suits?|dress(?:es)?|skirts?|blouses?|jackets?|coats?|shirts?|t-?shirts?"
        r"|jeans|trousers|shoes|boots|uniforms?|robes?|veils?|hats?|gloves?"
        r"|earrings?|rings?|watch|jewel|barcode|badge",
    ),
    (
        "body_look",
        r"tall|short|thin|thick|slim|stocky|heavy|slight|skin|pale|tanned|freckl"
        r"|hair|bald|beard|moustache|stubble|eyes?|face|cheeks?|jaw|scar|tattoo"
        r"|young|older|aged?|teenage|middle-aged|blond|brunette|red-?head",
    ),
    (
        "interface",
        r"glasses|goggles|HUD|head-?up|implant|exocortex|sensorium|earbud"
        r"|throat mike|wearable|augment|contact lens|spectacles",
    ),
    (
        "gesture_bearing",
        r"leans?|nods?|smiles?|frowns?|shrugs?|sighs?|stares?|glances?|grins?"
        r"|laughs?|winces?|slouch|straightens?|folds? (?:her|his|their) arms"
        r"|paces?|stands?|sits?|crouch|turns? (?:her|his|their) head",
    ),
    (
        "voice_manner",
        r"voice|accent|whispers?|mutters?|shouts?|drawl|lisp|tone|snaps?|murmurs?",
    ),
    (
        "props",
        r"carries|carrying|holds?|holding|clutch|pockets?|bags?|cases?|briefcase"
        r"|phone|terminal|slate|cup|glass|bottle|cigarette|notebook",
    ),
)

# The judgment slot. A harvest fills evidence; a face is decided by an agent and
# labeled as invented, never generated into place and shipped as if the source
# had specified it.
INVENTED_PENDING = {
    "provenance": "agent_invented_pending",
    "not_stross_canon": True,
    "age_range": "",
    "face": "",
    "hair": "",
    "skin_tone": "",
    "height_build": "",
    "default_expression": "",
    "signature_silhouette": "",
}


def name_gate_for(character: str) -> str:
    """`su_ang` → `\\bSu[ -]Ang\\b`. Underscores are however the name was keyed."""
    words = [w for w in re.split(r"[_\s-]+", character) if w]
    return r"\b" + r"[ -]".join(w.capitalize() for w in words) + r"\b"


def harvest_facets(units: list[dict], name_gate: str) -> list[dict]:
    """Every facet mention inside a sentence that names the character."""
    gate = re.compile(name_gate, re.I)
    rows: list[dict] = []
    for n, u in enumerate(units, 1):
        text = (u.get("text") or "").strip()
        if not text or not gate.search(text):
            continue
        for category, pattern in FACETS:
            # Each alternative is a whole word. Without the boundaries, "hat"
            # inside "what" and "stand" inside "understand" become wardrobe.
            if re.search(rf"\b(?:{pattern})\b", text, re.I):
                rows.append(
                    {
                        "category": category,
                        "unit_n": n,
                        "unit_id": u["id"],
                        "bucket": u["bucket"],
                        "quote": text,
                    }
                )
    rows.sort(key=lambda r: (r["category"], r["unit_n"]))
    return rows


def load_units(path: Path) -> list[dict]:
    data = yaml.safe_load(path.read_text())
    return list(data["units"])


def harvest_canon(units: list[dict], patterns: list[tuple[str, str]], name_gate: str | None) -> list[dict]:
    rows: list[dict] = []
    seen: set[tuple[str, int]] = set()
    gate = re.compile(name_gate, re.I) if name_gate else None
    for n, u in enumerate(units, 1):
        text = (u.get("text") or "").strip()
        if not text:
            continue
        if gate and not gate.search(text):
            # Still allow pattern hits that don't need the name if pattern itself is specific
            pass
        for category, pat in patterns:
            if re.search(pat, text, re.I):
                if gate and not gate.search(text) and category not in {"wardrobe", "bio_look"}:
                    # Prefer name-proximal hits for non-bio categories when gated
                    if not re.search(pat, text, re.I):
                        continue
                key = (category, n)
                if key in seen:
                    continue
                seen.add(key)
                rows.append(
                    {
                        "category": category,
                        "unit_n": n,
                        "unit_id": u["id"],
                        "bucket": u["bucket"],
                        "quote": text,
                    }
                )
    rows.sort(key=lambda r: (r["category"], r["unit_n"]))
    return rows


def harvest_implied(units: list[dict], rules: list[tuple[str, str]]) -> list[dict]:
    rows: list[dict] = []
    for note, pat in rules:
        hits = []
        for n, u in enumerate(units, 1):
            text = u.get("text") or ""
            if re.search(pat, text, re.I):
                hits.append(n)
        if hits:
            rows.append({"note": note, "unit_ns": hits[:12], "pattern": pat})
    return rows


def look_summary(display_name: str, invented: dict) -> str:
    return (
        f"{display_name}, {invented['age_range']}: {invented['face']}. "
        f"Hair: {invented['hair']}. Build: {invented['height_build']}. "
        f"Skin: {invented['skin_tone']}. Expression: {invented['default_expression']}. "
        f"Wardrobe silhouette (locked): {invented['signature_silhouette']}. "
        "Photoreal cinematic character reference, identity-stable, no logo text."
    )


def ref_provenance(character_key: str) -> dict:
    ref_dir = ROOT / "refs" / character_key
    images: list[str] = []
    if ref_dir.is_dir():
        for p in sorted(ref_dir.rglob("*")):
            if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                images.append(str(p.relative_to(ROOT)))
    return {
        "ref_root": str(ref_dir.relative_to(ROOT)) if ref_dir.is_dir() else None,
        "reference_images": images,
        "policy": (
            "Every reference_images entry must be traceable to this bible's "
            "canon harvest or invented_locked (labeled). Face-match measurement "
            "is a later gate."
        ),
    }


def build_generic_bible(units: list[dict], source: str, character: str) -> dict:
    """Bible for a character nobody has studied yet — the normal case per chapter.

    The mechanical half runs: name-gate the chapter, group the look evidence by
    facet, and open a labeled slot for each thing the text does not say. The
    judgment half does not: the agent reads the evidence and writes the locks,
    then flips provenance to `agent_invented`. A harvest that filled them itself
    would be inventing canon and hiding that it did.
    """
    gate = name_gate_for(character)
    canon = harvest_facets(units, gate)
    if not canon:
        raise SystemExit(
            f"no sentence in {source} both names {character!r} (gate {gate}) and "
            f"describes a look facet. Either the key does not match the name in "
            f"the text, or this character is never described — in which case they "
            f"need no bible, and the cut must not put a face on them."
        )
    return {
        "character": character,
        "bible_version": "v1",
        "source": source,
        "harvested_by": "name_gate + shared facet vocabulary (no per-character regex)",
        "name_gate": gate,
        "generator_policy": "cursor_generate_image",
        "gaps": [k for k, v in INVENTED_PENDING.items() if v == ""],
        "canon": canon,
        "implied": [],
        "invented_locked": dict(INVENTED_PENDING),
        "look_summary": None,
        "next_steps": [
            "Read the canon rows and fill invented_locked from what the text "
            "leaves unsaid, then set provenance: agent_invented.",
            "Write look_summary once the locks are filled — it is the identity "
            "prompt every GenerateImage call for this character carries.",
            f"Put a canonical reference under refs/{character}/ so the look is "
            f"pinned by an image, not only by words.",
        ],
        "provenance": ref_provenance(character),
    }


def build_bible(units: list[dict], source: str, character: str) -> dict:
    if character not in CHARACTERS:
        return build_generic_bible(units, source, character)
    profile = CHARACTERS[character]
    invented = dict(profile["invented_locked"])
    assert invented.get("provenance") in {"agent_invented", "agent_invented_pending"}
    invented["provenance"] = "agent_invented"
    invented["not_stross_canon"] = True
    ref_key = profile["ref_key"]
    return {
        "character": character if character != "manfred" else "manfred_macx",
        "bible_version": "v1",
        "source": source,
        "generator_policy": "cursor_generate_image",
        "prompt_source_for_scenes": "description_only",
        "gaps": [
            "face",
            "age_range",
            "hair",
            "skin_tone",
            "height",
            "build_detail",
        ],
        "canon": harvest_canon(
            units, profile["canon_patterns"], profile.get("name_gate")
        ),
        "implied": harvest_implied(units, profile["implied_rules"]),
        "invented_locked": invented,
        "look_summary": look_summary(profile["display_name"], invented),
        "provenance": ref_provenance(ref_key),
    }


def render_bible_html(bible: dict, out: Path, display_name: str) -> None:
    def esc(s: "str | None") -> str:
        # A pending bible has no look summary yet, and the console must show
        # that honestly rather than crash or invent one.
        s = "— not decided yet (invented locks pending)" if s is None else str(s)
        return (
            s.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
        )

    inv = bible["invented_locked"]
    rows = []
    for r in bible["canon"]:
        rows.append(
            "<tr>"
            f"<td>{esc(r['category'])}</td>"
            f"<td>S{r['unit_n']}</td>"
            f"<td>{esc(r['bucket'])}</td>"
            f"<td><code>{esc(r['unit_id'])}</code></td>"
            f"<td>{esc(r['quote'][:280])}</td>"
            "</tr>"
        )
    implied = "".join(
        f"<li>{esc(i['note'])} "
        f"(S{', S'.join(str(n) for n in i['unit_ns'])})</li>"
        for i in bible["implied"]
    )
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>{esc(display_name)} character bible {esc(bible['bible_version'])}</title>
<style>
body {{ font-family: ui-sans-serif, system-ui, sans-serif; margin: 1.5rem; max-width: 1100px; }}
h1,h2 {{ font-weight: 600; }}
.tag {{ display:inline-block; padding:0.1rem 0.45rem; border-radius:4px; font-size:0.8rem; }}
.canon {{ background:#dbeafe; }}
.invented {{ background:#fde68a; }}
table {{ border-collapse: collapse; width:100%; font-size:0.9rem; }}
td,th {{ border:1px solid #ddd; padding:0.4rem 0.5rem; vertical-align:top; }}
th {{ background:#f3f4f6; text-align:left; }}
pre {{ white-space:pre-wrap; background:#f9fafb; padding:0.75rem; border-radius:6px; }}
</style>
</head>
<body>
<h1>{esc(display_name)} — character bible <span class="tag invented">{esc(bible['bible_version'])}</span></h1>
<p>Source: <code>{esc(bible['source'])}</code>. Scene stills use description-only prompts;
this bible harvests <strong>all buckets</strong> for identity continuity.</p>
<h2>Look summary</h2>
<pre>{esc(bible['look_summary'])}</pre>
<h2>Invented (locked) <span class="tag invented">not Stross canon</span></h2>
<ul>
<li><strong>age:</strong> {esc(inv['age_range'])}</li>
<li><strong>face:</strong> {esc(inv['face'])}</li>
<li><strong>hair:</strong> {esc(inv['hair'])}</li>
<li><strong>skin:</strong> {esc(inv['skin_tone'])}</li>
<li><strong>build:</strong> {esc(inv['height_build'])}</li>
<li><strong>expression:</strong> {esc(inv['default_expression'])}</li>
<li><strong>silhouette:</strong> {esc(inv['signature_silhouette'])}</li>
</ul>
<h2>Gaps filled by invention</h2>
<p>{esc(', '.join(bible['gaps']))}</p>
<h2>Implied</h2>
<ul>{implied}</ul>
<h2>Canon harvest <span class="tag canon">script quotes</span></h2>
<table>
<thead><tr><th>Category</th><th>Cite</th><th>Bucket</th><th>Id</th><th>Quote</th></tr></thead>
<tbody>
{''.join(rows)}
</tbody>
</table>
</body>
</html>
"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--character",
        required=True,
        help="Character key as the text names them (boris, su_ang, annette, …)",
    )
    # A chapter is how the buckets file is found; defaulting to a studied
    # character's chapter would harvest the wrong book for a new one.
    ap.add_argument("--chapter", type=int, default=None)
    add_work_argument(ap)
    ap.add_argument("--buckets", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--html", type=Path, default=None)
    args = ap.parse_args()
    work = resolve_work(args.work)
    root = work.root

    char = args.character
    profile = CHARACTERS.get(char)
    if args.buckets:
        buckets = args.buckets if args.buckets.is_absolute() else root / args.buckets
    elif args.chapter:
        buckets = root / "movie" / f"ch{args.chapter:02d}_buckets_v1.yaml"
    elif profile and work.id == "accelerando":
        buckets = ROOT / profile["default_buckets"]
    else:
        raise SystemExit(
            f"{char!r} has no studied profile, so say which chapter to harvest: "
            f"--chapter N (or --buckets movie/ch0N_buckets_v1.yaml)"
        )
    if not buckets.is_file():
        raise SystemExit(f"no buckets YAML at {buckets} — classify the chapter first")
    out_key = "manfred_macx" if char == "manfred" else char
    out = args.out or (root / "data" / "characters" / f"{out_key}_bible.yaml")
    html = args.html or (root / "docs" / f"{out_key}_bible.html")
    if out_key == "manfred_macx" and args.html is None and work.id == "accelerando":
        html = ROOT / "docs" / "manfred_bible.html"

    units = load_units(buckets)
    rel = str(buckets.relative_to(ROOT)) if buckets.is_relative_to(ROOT) else str(buckets)
    bible = build_bible(units, rel, character=char)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        yaml.safe_dump(bible, sort_keys=False, allow_unicode=True, width=100)
    )
    display = profile["display_name"] if profile else char.replace("_", " ").title()
    render_bible_html(bible, html, display)
    prov = bible.get("provenance") or {}
    n_refs = len(prov.get("reference_images") or [])
    print(f"wrote {out} ({len(bible['canon'])} canon rows, {n_refs} ref images)")
    print(f"wrote {html}")
    if bible["invented_locked"]["provenance"] == "agent_invented_pending":
        print(
            f"{out.name} carries evidence only — the look is yours to decide. "
            f"Fill invented_locked and look_summary from the canon rows, then set "
            f"provenance: agent_invented. Do not generate a still for {char} until "
            f"then: an unlabeled invented look shipped as canon is the defect."
        )
    if n_refs == 0:
        ref_key = (profile or {}).get("ref_key") or out_key
        print(
            f"WARN: no refs images under refs/{ref_key}/ — provenance empty",
            file=__import__("sys").stderr,
        )


if __name__ == "__main__":
    main()
