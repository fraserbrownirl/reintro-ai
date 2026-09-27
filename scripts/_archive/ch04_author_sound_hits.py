#!/usr/bin/env python3
"""Author D8 accent hits into ch04 segment sound YAMLs (named sonic events)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from author_directed_cut import CHAPTER_SEGMENTS  # noqa: E402

# Map source cues → available procedural recipes in render_scene_sound.py
EVENTS: list[tuple[re.Pattern[str], str, str, float]] = [
    (re.compile(r"\b(phone|chirp|beep|ringtone)\b", re.I), "phone_chirp", "phone_chirp", 1.8),
    (re.compile(r"\b(gong|rings? like|bell)\b", re.I), "box_rings", "box_rings", 2.2),
    (re.compile(r"\b(glass|clink|bottle)\b", re.I), "glass_clink", "glass_clink", 1.5),
    (re.compile(r"\b(splash|water|pool)\b", re.I), "water_splash", "water_splash", 2.0),
    (re.compile(r"\b(bead|clatter|rattle)\b", re.I), "beads_clatter", "beads_clatter", 1.6),
    (re.compile(r"\b(tram|trolley)\b", re.I), "tram_bells", "tram_bells", 2.0),
]


def main() -> int:
    units = yaml.safe_load((ROOT / "movie/ch04_buckets_v1.yaml").read_text())["units"]
    for lo, hi, stem, _ in CHAPTER_SEGMENTS[4]:
        sound_path = ROOT / "movie" / f"{stem}_sound.yaml"
        if not sound_path.is_file():
            print(f"skip missing {sound_path.name}")
            continue
        doc = yaml.safe_load(sound_path.read_text())
        hits: list[dict] = []
        used_n: set[int] = set()
        for n in range(lo, hi + 1):
            if n in used_n:
                continue
            u = units[n - 1]
            if u.get("bucket") not in ("narration", "dialog"):
                continue
            text = u.get("text") or ""
            for pat, recipe, hid, dur in EVENTS:
                if not pat.search(text):
                    continue
                hits.append(
                    {
                        "id": f"{hid}_S{n}",
                        "at_spoken": n,
                        "at_offset_seconds": 0.3,
                        "duration_seconds": dur,
                        "level_db": -16,
                        "path": f"audio/ch04/sfx/{hid}_S{n}.wav",
                        "recipe": recipe,
                        "prompt": (
                            f"Short {recipe.replace('_', ' ')} accent, dry, no music, "
                            f"no speech — under spoken S{n}."
                        ),
                        "why": (
                            f"D8 accent: source-named sonic cue in S{n} "
                            f"({pat.pattern}) under VO."
                        ),
                    }
                )
                used_n.add(n)
                break
        doc["hits"] = hits
        sound_path.write_text(
            yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=100)
        )
        print(f"{stem}: hits={len(hits)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
