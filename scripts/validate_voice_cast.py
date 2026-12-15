#!/usr/bin/env python3
"""Gate: fail when a cast misses a cue, or a human speaker is off the say catalog.

Usage:
  python3 scripts/validate_voice_cast.py
  python3 scripts/validate_voice_cast.py --cues data/voice_cast_cues_ch02.yaml
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from say_voices import assignment_errors, installed_names, language_of, read_installed_file

ROOT = Path(__file__).resolve().parents[1]

KOKORO_PREFIX_LANG = {
    "af": "American", "am": "American",
    "bf": "British", "bm": "British",
    "ef": "Spanish", "em": "Spanish",
    "ff": "French",
    "hf": "Hindi", "hm": "Hindi",
    "if": "Italian", "im": "Italian",
    "jf": "Japanese", "jm": "Japanese",
    "pf": "Portuguese", "pm": "Portuguese",
    "zf": "Chinese", "zm": "Chinese",
}

# macOS `say -v` English voices → harvest language labels (free TTS path).
SAY_VOICE_LANG = {
    "Samantha": "American",
    "Alex": "American",
    "Fred": "American",
    "Ralph": "American",
    "Kathy": "American",
    "Junior": "American",
    "Albert": "American",
    "Bad News": "American",
    "Good News": "American",
    "Whisper": "American",
    "Zarvox": "American",
    "Eddy (English (US))": "American",
    "Flo (English (US))": "American",
    "Reed (English (US))": "American",
    "Rocko (English (US))": "American",
    "Sandy (English (US))": "American",
    "Shelley (English (US))": "American",
    "Grandma (English (US))": "American",
    "Grandpa (English (US))": "American",
    "Daniel": "British",
    "Eddy (English (UK))": "British",
    "Flo (English (UK))": "British",
    "Reed (English (UK))": "British",
    "Rocko (English (UK))": "British",
    "Sandy (English (UK))": "British",
    "Shelley (English (UK))": "British",
    "Grandma (English (UK))": "British",
    "Grandpa (English (UK))": "British",
    "Karen": "Australian",
    "Moira": "Irish",
    "Tessa": "South African",
    "Rishi": "Indian",
    "Aman": "Indian",
    "Tara": "Indian",
}


def voice_native_language(model: str, voice: str, entry: dict | None = None) -> str | None:
    if entry and entry.get("say_language"):
        return str(entry["say_language"])
    if model == "tts-kokoro":
        return KOKORO_PREFIX_LANG.get(voice.split("_")[0])
    if model == "macos_say" or (entry and entry.get("say_voice")):
        say_v = (entry or {}).get("say_voice") or voice
        return language_of(say_v) or SAY_VOICE_LANG.get(say_v)
    return None


def can_express_accent(
    cast: dict, entry: dict, required: str, style_capable: set[str]
) -> bool:
    """True when cast can express required accent (native, style, or labeled free approx)."""
    model = entry.get("model") or cast.get("default_model")
    voice = entry.get("voice") or entry.get("say_voice") or ""
    native = voice_native_language(model, voice, entry)
    if native == required:
        return True
    # Morningside / "English" cues: British say voices satisfy.
    if required == "English" and native == "British":
        return True
    if model in style_capable and (entry.get("style_preamble") or "").strip():
        return required.lower() in entry["style_preamble"].lower()
    # Free TTS cannot do Gemini-style accents; allow explicit approximation
    # when notes name the required accent (labeled, not silent stub).
    if entry.get("free_tts_approximation"):
        note = ((entry.get("notes") or "") + " " + (entry.get("style_preamble") or "")).lower()
        if required.lower() in note:
            return True
    return False


def validate(cast: dict, cues: dict) -> list[str]:
    errors: list[str] = []
    voices = cast.get("voices") or {}
    style_capable = set(cast.get("style_capable_models") or [])

    acknowledged: dict[int, list[str]] = {}
    trait_ack: dict[tuple[int, str], list[str]] = {}
    for name, v in voices.items():
        for n in v.get("acknowledges_cues") or []:
            acknowledged.setdefault(int(n), []).append(name)
        for item in v.get("acknowledges_traits") or []:
            # item: {unit_n, trait} or "122:accent"
            if isinstance(item, dict):
                key = (int(item["unit_n"]), str(item["trait"]))
            else:
                n_s, _, trait = str(item).partition(":")
                key = (int(n_s), trait)
            trait_ack.setdefault(key, []).append(name)

    for cue in cues.get("accent_cues") or []:
        n = cue["unit_n"]
        owners = acknowledged.get(n, [])
        langs = cue.get("languages") or []
        if not owners:
            errors.append(
                f"S{n}: accent cue {langs or ['(trait-only)']} is UNACKNOWLEDGED — "
                f"no speaker claims it. Quote: {cue['quote'][:100]!r}"
            )
            continue
        if len(owners) > 1:
            errors.append(f"S{n}: accent cue claimed by multiple speakers {owners}")

        for owner in owners:
            v = voices[owner]
            model = v.get("model") or cast.get("default_model")
            voice = v.get("voice") or v.get("say_voice")
            required = v.get("required_accent")
            if langs:
                if not required:
                    errors.append(
                        f"{owner}: acknowledges S{n} but declares no required_accent"
                    )
                    continue
                if required not in langs:
                    errors.append(
                        f"{owner}: required_accent={required!r} does not match cue "
                        f"S{n} languages {langs}"
                    )
                if can_express_accent(cast, v, required, style_capable):
                    continue
                native = voice_native_language(model, voice or "", v)
                errors.append(
                    f"{owner}: model={model} voice={voice} CANNOT express required "
                    f"accent {required!r} (native={native}). Escalate to a "
                    f"style-capable model {sorted(style_capable)} with a "
                    f"style_preamble, pick a voice native to {required}, or set "
                    f"free_tts_approximation: true with notes naming the accent."
                )
            else:
                # Trait-only accent (e.g. "different") — acknowledgment is enough,
                # but cast should note the trait in style_preamble or notes.
                note = (v.get("style_preamble") or "") + " " + (v.get("notes") or "")
                if "accent" not in note.lower() and not v.get("required_accent"):
                    errors.append(
                        f"{owner}: acknowledges trait-only accent S{n} but notes/"
                        f"style_preamble do not mention accent"
                    )

    for cue in cues.get("trait_cues") or []:
        n = int(cue["unit_n"])
        trait = str(cue.get("trait") or "trait")
        owners = trait_ack.get((n, trait), [])
        # Also accept acknowledges_cues for backward compat on voice_quality
        if not owners and n in acknowledged:
            owners = acknowledged[n]
        if not owners:
            errors.append(
                f"S{n}: trait cue {trait!r} is UNACKNOWLEDGED. "
                f"Quote: {cue['quote'][:100]!r}"
            )

    for name, v in voices.items():
        required = v.get("required_accent")
        if not required:
            continue
        if can_express_accent(cast, v, required, style_capable):
            continue
        errors.append(
            f"{name}: declares required_accent={required!r} but cannot express it"
        )

    return errors


def _resolve(path: Path) -> Path:
    return path if path.is_absolute() else ROOT / path


def run(cast_path: Path, cues_path: Path, installed: set[str] | None = None) -> list[str]:
    cast_path = _resolve(cast_path)
    cues_path = _resolve(cues_path)
    if not cast_path.is_file():
        return [f"missing {cast_path} — write the cast before validating cues"]
    cast = yaml.safe_load(cast_path.read_text())
    if not cues_path.is_file():
        return [
            f"missing {cues_path} — run python3 scripts/harvest_voice_cast.py first"
        ]
    cues = yaml.safe_load(cues_path.read_text())
    errors = validate(cast, cues)
    if installed is None:
        try:
            installed = installed_names()
        except RuntimeError as exc:
            return errors + [str(exc)]
    errors.extend(assignment_errors(cast, installed))
    return errors


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cast", type=Path, default=ROOT / "data" / "voice_cast.yaml")
    ap.add_argument("--cues", type=Path, default=ROOT / "data" / "voice_cast_cues.yaml")
    ap.add_argument(
        "--installed",
        type=Path,
        help="newline-separated voice names (tests). Default: say -v '?'",
    )
    args = ap.parse_args()

    installed = read_installed_file(_resolve(args.installed)) if args.installed else None
    errors = run(args.cast, args.cues, installed)
    if errors:
        print("FAIL voice cast validation:")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)
    print(f"PASS voice cast ({args.cues})")


if __name__ == "__main__":
    main()
