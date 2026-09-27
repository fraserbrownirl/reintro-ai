#!/usr/bin/env python3
"""Prune ch04 crumb plates; append multi-angle ranks until tip capacity + D16 variety.

Multi-angle ranks ≥2 use non-medium compositions only so inventory prefix share
stays under validate_plate_variety's MAX_PREFIX_SHARE (medium monoculture class 25).
"""
from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from author_directed_cut import (  # noqa: E402
    CHAPTER_SEGMENTS,
    MAX_PREFIX_SHARE,
    NARR_CAP,
    TIGHT_HOLD_CAP,
    classify_size,
    ffprobe_duration,
    norm_prefix,
)
from build_plates import (  # noqa: E402
    COMPOSITION_CYCLE,
    is_excluded,
    make_prompt,
    pick_refs,
)
from cut_timing import build_spoken_spine  # noqa: E402

# Multi-angle ranks must not reinforce medium monoculture (D16 / class 25).
# Rank 1 may be medium from build_plates; ranks ≥2 cycle non-medium only.
NON_MEDIUM_CYCLE = [
    c for c in COMPOSITION_CYCLE if "Medium mid-shot" not in c[0]
]
assert len(NON_MEDIUM_CYCLE) >= 3, "need ≥3 non-medium composition classes"

CRUMB = re.compile(
    r"^(Her|His|Amber|Sadeq|Ang|She|He|The queen's)\s+"
    r"(eyes narrow|breathes|tenses|interrupts|snarls|expression|"
    r"stifles|frowns|sounds dubious|glances|twitches|shrugs|"
    r"lips twitch|smile returns)\b",
    re.I,
)
CRUMB2 = re.compile(r"^(Even a honey bucket|It hardly seems real)\.?$", re.I)


def main() -> int:
    plates_path = ROOT / "movie/ch04_plates.yaml"
    doc = yaml.safe_load(plates_path.read_text())
    units = yaml.safe_load((ROOT / "movie/ch04_buckets_v1.yaml").read_text())["units"]
    by_n = {i + 1: u for i, u in enumerate(units)}

    kept: list[dict] = []
    pruned: list[str] = []
    for p in doc["plates"]:
        text = (p.get("description_text") or "").strip()
        u = by_n.get(p["source_unit_n"])
        reason = is_excluded(u) if u else None
        crumbish = bool(CRUMB.match(text) or CRUMB2.match(text))
        short_affect = len(text.split()) <= 5 and bool(
            re.search(
                r"\b(narrow|breathes|tenses|interrupts|snarls|frowns|shrugs|"
                r"glances|twitches|smile|snort|dubious)\b",
                text,
                re.I,
            )
        )
        if reason or crumbish or short_affect:
            pruned.append(p["id"])
            continue
        kept.append(p)
    print(f"pruned {len(pruned)} crumbs", flush=True)
    doc["plates"] = kept
    by_id = {p["id"]: p for p in kept}

    tts = {
        L["n"]: L
        for L in yaml.safe_load(
            (ROOT / "data/tts/ch04_fresh_v1_manifest.yaml").read_text()
        )["lines"]
    }
    still = ROOT / "out/ch04/stills"

    def declared(lo: int, hi: int) -> list[dict]:
        return [p for p in doc["plates"] if lo <= p["source_unit_n"] <= hi]

    added: list[str] = []

    def prefix_share(local: list[dict]) -> tuple[float, str]:
        if not local:
            return 0.0, ""
        c = Counter(norm_prefix(p.get("prompt") or "") for p in local)
        top, n = c.most_common(1)[0]
        return n / len(local), top

    def append_angle(n: int, nxt: int) -> dict | None:
        u = units[n - 1]
        framing, size_brief = NON_MEDIUM_CYCLE[(nxt - 2) % len(NON_MEDIUM_CYCLE)]
        phrase = re.sub(r"\s+", " ", (u.get("text") or "").strip())
        words = phrase.split()
        sp = " ".join(words[: min(12, len(words))])
        if sp not in u["text"]:
            for k in range(min(12, len(words)), 3, -1):
                cand = " ".join(words[:k])
                if cand in u["text"]:
                    sp = cand
                    break
        pid = f"plate_S{n}_{nxt}"
        if pid in by_id:
            ranks[n].add(nxt)
            return None
        entry = {
            "id": pid,
            "source_unit_n": n,
            "source_unit_id": u["id"],
            "bucket": "description",
            "stages_phrase": sp,
            "description_text": phrase,
            "framing": framing,
            "prompt": make_prompt(sp, framing, u["text"], size_brief),
            "reference_images": pick_refs(u["text"], default_identity="amber"),
            "still_path": f"out/ch04/stills/{pid}.png",
            "reuse_of": None,
            "generator": "cursor_generate_image",
            "aspect_ratio": "16:9",
            "angle_rank": nxt,
        }
        doc["plates"].append(entry)
        by_id[pid] = entry
        ranks[n].add(nxt)
        added.append(pid)
        return entry

    for lo, hi, stem, _ in CHAPTER_SEGMENTS[4]:
        print(f"capacity+variety {stem}…", flush=True)
        spine = build_spoken_spine(units, lo, hi, tts, {}, ffprobe_duration, ROOT)
        dur = spine[-1]["end"] if spine else 0.0
        need = max(5, int(dur / (NARR_CAP * TIGHT_HOLD_CAP) + 0.999))
        desc_ns = [
            n
            for n in range(lo, hi + 1)
            if units[n - 1].get("bucket") == "description"
            and not is_excluded(units[n - 1])
            and not CRUMB.match((units[n - 1].get("text") or "").strip())
        ]
        ranks: dict[int, set[int]] = defaultdict(set)
        for p in declared(lo, hi):
            m = re.match(r"plate_S(\d+)_(\d+)$", p["id"])
            if m:
                ranks[int(m.group(1))].add(int(m.group(2)))

        def next_rank(n: int) -> int | None:
            used = ranks[n]
            nxt = 2
            while nxt in used:
                nxt += 1
            return nxt if nxt <= 5 else None

        guard = 0
        while guard < 500:
            guard += 1
            local = declared(lo, hi)
            share, top = prefix_share(local)
            capacity_ok = len(local) >= need and len(local) * NARR_CAP * TIGHT_HOLD_CAP >= dur
            variety_ok = share <= MAX_PREFIX_SHARE
            if capacity_ok and variety_ok:
                break
            progressed = False
            # Prefer topping up units that currently only have medium plates.
            order = sorted(
                desc_ns,
                key=lambda n: (
                    0
                    if any(
                        classify_size(by_id[f"plate_S{n}_{r}"].get("prompt") or "")
                        == "medium"
                        for r in ranks[n]
                        if f"plate_S{n}_{r}" in by_id
                    )
                    and not any(
                        classify_size(by_id[f"plate_S{n}_{r}"].get("prompt") or "")
                        != "medium"
                        for r in ranks[n]
                        if f"plate_S{n}_{r}" in by_id
                    )
                    else 1,
                    -len(ranks[n]),
                    n,
                ),
            )
            for n in order:
                local = declared(lo, hi)
                share, _ = prefix_share(local)
                capacity_ok = (
                    len(local) >= need
                    and len(local) * NARR_CAP * TIGHT_HOLD_CAP >= dur
                )
                variety_ok = share <= MAX_PREFIX_SHARE
                if capacity_ok and variety_ok:
                    break
                nxt = next_rank(n)
                if nxt is None:
                    continue
                if append_angle(n, nxt):
                    progressed = True
                    if not capacity_ok:
                        # capacity pass: one per outer loop wave is fine
                        break
            if not progressed:
                break
        have = len(declared(lo, hi))
        share, top = prefix_share(declared(lo, hi))
        status = "OK" if have >= need and share <= MAX_PREFIX_SHARE else "STILL SHORT"
        print(
            f"{stem}: need≥{need} have={have} dur={dur:.0f}s "
            f"prefix_share={share:.0%} {status}",
            flush=True,
        )

    doc["plate_count"] = len(doc["plates"])
    doc["notes"] = (
        "ch04 inventory: amber default identity; multi-angle harvest for tip "
        "capacity + D16 prefix variety (non-medium ranks ≥2); no place_hold bridging."
    )
    plates_path.write_text(
        yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=110)
    )
    missing = [
        p["id"] for p in doc["plates"] if not (still / f"{p['id']}.png").exists()
    ]
    Path("/tmp/ch04_missing_stills.txt").write_text("\n".join(missing) + "\n")
    print(
        f"total={len(doc['plates'])} multi_added={len(added)} missing={len(missing)}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
