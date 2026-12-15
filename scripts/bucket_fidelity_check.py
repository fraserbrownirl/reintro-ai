#!/usr/bin/env python3
"""Fidelity + schema + contradiction + long-description spot-check for bucket YAML."""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from accelerando5.cite import assign_cites  # noqa: E402
from thresholds import threshold  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
from build_buckets import next_says_unspoken  # noqa: E402
CLOSED = {"dialog", "narration", "description"}
DEICTIC = re.compile(
    r"\b(in return|because of that|who it'?s going to be|that(?:'s| is) why|"
    r"the same|those|these|such)\b",
    re.I,
)
THESISISH = re.compile(
    r"\b(very rich indeed|making strangers rich|mood holds|money is a symptom|"
    r"state vector|defect|open source)\b",
    re.I,
)


def fail(msg: str) -> None:
    print(f"FAIL: {msg}", file=sys.stderr)
    raise SystemExit(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    # No default chapter: a gate that silently checks ch01 while the operator
    # believes it cleared ch05 reports a PASS about the wrong movie.
    ap.add_argument("yaml_path", type=Path)
    args = ap.parse_args()

    doc = yaml.safe_load(args.yaml_path.read_text())
    units = doc.get("units") or []
    if not units:
        fail("no units")

    src_meta = doc.get("source") or {}
    source_path = Path(src_meta["path"])
    if not source_path.is_absolute():
        source_path = ROOT / source_path
    start = int(src_meta["line_start"])
    end = int(src_meta["line_end"])
    lines = source_path.read_text(encoding="utf-8").splitlines()

    by_line: dict[int, str] = defaultdict(str)
    for u in units:
        lo, hi = u["source_lines"]
        if lo != hi:
            fail(f"unit {u.get('id')} spans multiple lines {lo}-{hi} (unsupported in v1)")
        by_line[lo] += u["text"]
    for i in range(start, end + 1):
        if by_line.get(i, "") != lines[i - 1]:
            fail(
                f"line {i} reconstruct mismatch\n"
                f"  got: {by_line.get(i, '')!r}\n"
                f"  exp: {lines[i - 1]!r}"
            )
    print(f"OK fidelity lines {start}-{end}")

    sha = hashlib.sha256(source_path.read_bytes()).hexdigest()
    if src_meta.get("sha256") and src_meta["sha256"] != sha:
        fail(f"source sha256 drift: meta={src_meta['sha256'][:12]}… disk={sha[:12]}…")

    for u in units:
        if u.get("bucket") not in CLOSED:
            fail(f"{u.get('id')} bad bucket {u.get('bucket')!r}")
        if not (u.get("reason") or "").strip():
            fail(f"{u.get('id')} missing reason")
        if "text" not in u:
            fail(f"{u.get('id')} missing text")

    print(f"OK schema units={len(units)}")

    description_only = _description_only_rules()
    for u in units:
        if u.get("bucket") not in ("narration", "dialog"):
            continue
        cited = set(re.findall(r"\b(R\d+[a-z]?)\b", u.get("reason") or ""))
        bad = sorted(cited & description_only)
        if bad:
            fail(
                f"{u.get('id')}: {u.get('bucket')} cites description-only rule "
                f"{', '.join(bad)} — that rule's bucket is picture-only; "
                f"the director re-decides this sentence (class 8 / class 12)"
            )
    print("OK cited rule allows the bucket")

    expected_cites = assign_cites(units)
    for u, exp in zip(units, expected_cites):
        got = u.get("cite")
        if got is not None and got != exp:
            fail(f"{u.get('id')} cite drift: yaml={got!r} expected={exp!r}")
    print(f"OK sentence cites (S1..Sn; optional yaml cite fields match) e.g. {expected_cites[0]}")

    # Contradiction: deictic narration without prior thesis-ish audio
    # Thesis/deictic patterns are advisory and chapter-agnostic wording only —
    # do not embed plot-phrase allowlists as the sole general gate.
    audio_so_far = []
    for u in units:
        if u["bucket"] in {"dialog", "narration"}:
            if u["bucket"] == "narration" and DEICTIC.search(u["text"] or ""):
                prior = " ".join(audio_so_far)
                t = (u["text"] or "").lower()
                if "who it's going to be" in t or "who its going to be" in t.replace(
                    "'", ""
                ):
                    if not THESISISH.search(prior):
                        fail(
                            f"contradiction {u.get('id')}: "
                            f"'who it\\'s going to be' without prior thesis in audio"
                        )
            audio_so_far.append(u["text"])

    # A performed line the next sentence says was never uttered.
    for i, u in enumerate(units):
        if u.get("bucket") != "dialog":
            continue
        nxt = units[i + 1] if i + 1 < len(units) else None
        if nxt and next_says_unspoken(nxt.get("text") or ""):
            fail(
                f"contradiction {u.get('id')}: dialog the next unit says was "
                f"not spoken (R1 withheld speech)"
            )

    # Quote-parity / dialog-shaped text parked in description (split-quote class)
    for i, u in enumerate(units):
        if u["bucket"] != "description":
            continue
        t = (u.get("text") or "").strip()
        if not t:
            continue
        # Closing half of a quotation without a leading opener
        if '"' in t and not t.startswith('"') and t.endswith('"'):
            prev = units[i - 1] if i else None
            if prev and prev.get("bucket") == "dialog":
                fail(
                    f"contradiction {u.get('id')}: quote-continuation speech in "
                    f"description after dialog (want dialog / R1)"
                )
        # Whole-line quoted speech demoted to description
        if t.startswith('"') and t.endswith('"') and len(t.split()) >= 3:
            fail(
                f"contradiction {u.get('id')}: quoted speech parked in description "
                f"(want dialog / R1)"
            )
    print("OK contradiction scan")

    # Degenerate-classification caps (mechanical, no rejudging): a judged
    # chapter sits far under these; a defaulted/regex chapter blows them.
    max_nr = threshold("classification.max_needs_review_share")
    nr = sum(1 for u in units if u.get("needs_review")) / len(units)
    if nr > max_nr:
        fail(f"needs_review {nr:.1%} > {max_nr:.0%} — chapter shipped unjudged")
    narr = [u for u in units if u["bucket"] == "narration"]
    r5ish = re.compile(r"\bR5\b.*(default|tie)|default\s*[—-]", re.I)
    r5 = (
        sum(1 for u in narr if r5ish.search(u.get("reason") or "")) / len(narr)
        if narr else 0.0
    )
    max_r5 = threshold("classification.max_r5_default_share")
    if r5 > max_r5:
        fail(f"R5-default narration share {r5:.1%} > {max_r5:.0%} — tie is a last resort")
    dangling = [
        u["id"] for u in units
        if u["bucket"] == "description"
        and (u.get("text") or "").strip().endswith('"')
        and (u.get("text") or "").count('"') % 2 == 1
    ]
    if dangling:
        fail(f"dangling-quote description(s) {dangling[:5]} — split-quotation "
             f"continuation misfiled as unspoken (R1)")
    print(f"OK degenerate caps (needs_review {nr:.1%}, R5-default {r5:.1%})")

    long_desc = [
        u
        for u in units
        if u["bucket"] == "description" and len((u["text"] or "").split()) > 40
    ]
    print(f"SPOT-CHECK long description units (>40 words): {len(long_desc)}")
    for u in long_desc:
        print(f"  - {u['id']} words={len(u['text'].split())} line={u['source_lines'][0]}")
        print(f"    {u['text'][:100]!r}…")

    c = Counter(u["bucket"] for u in units)
    words: Counter = Counter()
    for u in units:
        words[u["bucket"]] += len((u["text"] or "").split())
    print("stats units", dict(c))
    print("stats words", dict(words))
    print("PASS", args.yaml_path)
    return 0


def _description_only_rules() -> set[str]:
    """Rule ids whose bucket is picture-only, so they cannot decide narration."""
    ids: set[str] = set()
    for path in sorted((ROOT / "rules" / "classification").glob("R*.yaml")):
        doc = yaml.safe_load(path.read_text()) or {}
        if str(doc.get("bucket") or "") == "description" and doc.get("id"):
            ids.add(str(doc["id"]))
    return ids


if __name__ == "__main__":
    raise SystemExit(main())
