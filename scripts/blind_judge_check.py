#!/usr/bin/env python3
"""AUDIT instrument: blind re-judge sampling for classification quality.

Not a build step — the build runs straight through (bucket_fidelity_check
carries the mechanical degenerate caps). When the production-audit skill
audits a chapter's classification, an independent agent re-applies R1-R5 to
a stratified BLIND sample (text only, no assigned buckets) and this script
scores agreement against the shipped buckets YAML. Disagreements become
rule edits + re-run from the first disagreed S — compounding the build
skill toward one-shot quality.

Two modes:

  --emit   deterministic stratified sample -> blind sheet (n + text only)
           data/classify_batches_ch0N/_blind/blind_sheet.json
  --score  compare the judge's blind_out.json [{n, bucket}] to the buckets
           YAML; PASS needs agreement >= 0.9 AND mechanical caps:
             needs_review  <= 10% of units
             R5/default    <= 20% of narration reasons
             quote-parity  no description unit with dangling quote mark

Sample selection is seeded from the segments file hash — same chapter, same
sample; no way to cherry-pick. Strata target the historically hard classes:
post-scene-break units, interior-verb prose, mixed-claim length, quote-mark
prose (split-quotation class), plus uniform coverage.

Usage:
  python3 scripts/blind_judge_check.py --emit  --buckets movie/ch03_buckets_v1.yaml --segments data/ch03_segments.json
  # independent agent fills _blind/blind_out.json from the sheet, then:
  python3 scripts/blind_judge_check.py --score --buckets movie/ch03_buckets_v1.yaml --segments data/ch03_segments.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from pathlib import Path

import yaml
from thresholds import threshold

ROOT = Path(__file__).resolve().parents[1]

SAMPLE_N = threshold("blind_judge.sample_size")
MIN_AGREEMENT = threshold("blind_judge.min_agreement")
MAX_NEEDS_REVIEW = threshold("classification.max_needs_review_share")
MAX_R5_SHARE = threshold("classification.max_r5_default_share")

INTERIOR = re.compile(
    r"\b(thinks?|feels?|wonders?|realiz|knows?|remembers?|decides?|wants?|"
    r"getting (weird|bizarre)|too (weird|bizarre))\b", re.I,
)
R5ISH = re.compile(r"\bR5\b|default|tie\b", re.I)


def blind_dir(buckets_path: Path) -> Path:
    m = re.search(r"ch(\d+)", buckets_path.name)
    ch = m.group(1) if m else "XX"
    parent = buckets_path.resolve().parent
    if parent.name == "movie" and (parent.parent / "work.yaml").is_file():
        base = parent.parent / "data"
    else:
        base = ROOT / "data"
    d = base / f"classify_batches_ch{ch}" / "_blind"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load(buckets_path: Path, segments_path: Path):
    units = yaml.safe_load(buckets_path.read_text())["units"]
    spans = json.loads(segments_path.read_text())["spans"]
    if len(units) != len(spans):
        raise SystemExit(
            f"unit/span count mismatch: {len(units)} vs {len(spans)}"
        )
    return units, spans


def pick_sample(spans: list[dict], seed: str) -> list[int]:
    rng = random.Random(seed)
    n = len(spans)
    pool: dict[str, list[int]] = {
        "post_break": [], "interior": [], "quote_prose": [], "long": [],
    }
    prev_break = False
    for i, sp in enumerate(spans):
        text = sp.get("text", "")
        kind = sp.get("kind", "prose")
        if prev_break and kind == "prose":
            pool["post_break"].append(i + 1)
        prev_break = kind == "scene_break"
        if kind != "prose":
            continue
        if INTERIOR.search(text):
            pool["interior"].append(i + 1)
        if '"' in text:
            pool["quote_prose"].append(i + 1)
        if len(text.split()) >= 30:
            pool["long"].append(i + 1)
    chosen: list[int] = []
    per_stratum = SAMPLE_N // 6  # 4 strata get 1/6 each; uniform gets 2/6
    for key in ("post_break", "interior", "quote_prose", "long"):
        cands = [c for c in pool[key] if c not in chosen]
        rng.shuffle(cands)
        chosen.extend(cands[:per_stratum])
    uniform = [i + 1 for i, sp in enumerate(spans) if sp.get("kind") == "prose"
               and (i + 1) not in chosen]
    rng.shuffle(uniform)
    chosen.extend(uniform[: SAMPLE_N - len(chosen)])
    return sorted(chosen[:SAMPLE_N])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--buckets", type=Path, required=True)
    ap.add_argument("--segments", type=Path, required=True)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--emit", action="store_true")
    mode.add_argument("--score", action="store_true")
    args = ap.parse_args()

    bpath = args.buckets if args.buckets.is_absolute() else ROOT / args.buckets
    spath = args.segments if args.segments.is_absolute() else ROOT / args.segments
    units, spans = load(bpath, spath)
    seed = hashlib.sha256(spath.read_bytes()).hexdigest()
    sample = pick_sample(spans, seed)
    bdir = blind_dir(bpath)

    if args.emit:
        sheet = [
            {
                "n": n,
                "text": spans[n - 1]["text"],
                "bucket": None,
                "reason": None,
            }
            for n in sample
        ]
        out = bdir / "blind_sheet.json"
        out.write_text(json.dumps(sheet, indent=1, ensure_ascii=False))
        print(
            f"emitted {len(sheet)} blind units -> {out.relative_to(ROOT)}\n"
            f"An INDEPENDENT agent (not the batch judge) applies R1-R5 to the\n"
            f"text alone and writes bucket+reason per entry to\n"
            f"{(bdir / 'blind_out.json').relative_to(ROOT)} — without opening\n"
            f"the buckets YAML. Then run --score."
        )
        return

    out_path = bdir / "blind_out.json"
    if not out_path.is_file():
        raise SystemExit(f"missing {out_path} — run --emit and judge it first")
    judged = {int(e["n"]): e["bucket"] for e in json.loads(out_path.read_text())}
    missing = [n for n in sample if n not in judged or judged[n] not in
               ("dialog", "narration", "description")]
    if missing:
        raise SystemExit(f"blind_out incomplete/invalid for units: {missing}")

    agree = [n for n in sample if judged[n] == units[n - 1]["bucket"]]
    disagreements = [
        (n, judged[n], units[n - 1]["bucket"]) for n in sample
        if judged[n] != units[n - 1]["bucket"]
    ]
    rate = len(agree) / len(sample)

    nr = sum(1 for u in units if u.get("needs_review")) / len(units)
    narr = [u for u in units if u["bucket"] == "narration"]
    r5 = (sum(1 for u in narr if R5ISH.search(u.get("reason", ""))) / len(narr)
          if narr else 0.0)
    dangling = [
        i + 1 for i, u in enumerate(units)
        if u["bucket"] == "description"
        and (u.get("text", "").strip().endswith('"')
             and u.get("text", "").count('"') % 2 == 1)
    ]

    print(f"blind agreement: {len(agree)}/{len(sample)} = {rate:.0%} "
          f"(need >= {MIN_AGREEMENT:.0%})")
    for n, mine, theirs in disagreements:
        print(f"  disagree S{n}: blind={mine} shipped={theirs} — "
              f"{spans[n - 1]['text'][:70]!r}")
    print(f"needs_review: {nr:.1%} (cap {MAX_NEEDS_REVIEW:.0%}) | "
          f"R5/default narration share: {r5:.1%} (cap {MAX_R5_SHARE:.0%}) | "
          f"dangling-quote descriptions: {dangling or 'none'}")

    ok = (rate >= MIN_AGREEMENT and nr <= MAX_NEEDS_REVIEW
          and r5 <= MAX_R5_SHARE and not dangling)
    if ok:
        print(f"PASS blind-judge gate ({bpath.relative_to(ROOT)}) — "
              f"proceed to plates/TTS spend")
    else:
        print("FAIL blind-judge gate — fix rules / re-judge from the first "
              "disagreed S, then re-run. Do NOT proceed to spend.")
        sys.exit(1)


if __name__ == "__main__":
    main()
