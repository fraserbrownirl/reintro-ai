#!/usr/bin/env python3
"""Write the catalog voice onto each macOS speaker.

The agent has already judged say_role. This command does not judge. It seats
the first installed preference for that role and refuses a compact fallback.

  python3 scripts/assign_say_voices.py --cast data/voice_cast.yaml --write
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from say_voices import installed_names, plan, read_installed_file

ROOT = Path(__file__).resolve().parents[1]


def _resolve(path: Path) -> Path:
    return path if path.is_absolute() else ROOT / path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cast", type=Path, required=True)
    ap.add_argument("--write", action="store_true", help="record the assigned say_voice")
    ap.add_argument(
        "--installed",
        type=Path,
        help="newline-separated voice names (tests). Default: say -v '?'",
    )
    args = ap.parse_args()

    cast_path = _resolve(args.cast)
    if not cast_path.is_file():
        raise SystemExit(f"missing {cast_path}")
    cast = yaml.safe_load(cast_path.read_text()) or {}
    try:
        installed = (
            read_installed_file(_resolve(args.installed))
            if args.installed
            else installed_names()
        )
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc

    planned, errors, reused = plan(cast, installed)
    if errors:
        print("FAIL say voice assignment:")
        for err in errors:
            print(f"  - {err}")
        sys.exit(1)

    changed = False
    for name, voice in planned.items():
        entry = cast["voices"][name]
        entry.pop("catalog_exhausted", None)
        if entry.get("say_voice") != voice or entry.get("voice") != voice:
            entry["say_voice"] = voice
            entry["voice"] = voice
            entry.setdefault("model", "macos_say")
            changed = True
        if name in reused:
            if not entry.get("voice_reused"):
                entry["voice_reused"] = True
                changed = True
            note = (entry.get("notes") or "").rstrip()
            if "Voice reused:" not in note:
                extra = (
                    "Voice reused: the Premium and Enhanced list is already "
                    "seated, and this speaker does not share a scene with the "
                    "other holder."
                )
                entry["notes"] = f"{note}\n{extra}".strip() if note else extra
                changed = True
        elif entry.get("voice_reused"):
            entry.pop("voice_reused", None)
            changed = True
        if entry.get("say_role") == "child_male":
            note = entry.get("notes") or ""
            if "no neural boy" not in note:
                extra = (
                    "Age is invented: Apple ships no neural boy, so this is "
                    "an adult voice."
                )
                entry["notes"] = f"{note.rstrip()}\n{extra}".strip()
                changed = True
        tag = " (reused)" if name in reused else ""
        print(f"{name}: {voice}{tag}")

    if args.write and changed:
        cast_path.write_text(yaml.safe_dump(cast, sort_keys=False, allow_unicode=True))
        print(f"wrote {cast_path}")
    elif args.write:
        print(f"unchanged {cast_path}")


if __name__ == "__main__":
    main()
