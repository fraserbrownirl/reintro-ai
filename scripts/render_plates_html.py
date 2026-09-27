#!/usr/bin/env python3
"""Render a review HTML for a description-only plates package."""

from __future__ import annotations

import argparse
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def esc(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plates", type=Path, required=True)
    # Derived from --plates: a default output path belongs to one chapter and
    # silently overwrites its review page when you render another.
    ap.add_argument("--out", type=Path, help="default: docs/<plates stem>_stills.html")
    args = ap.parse_args()
    args.plates = args.plates if args.plates.is_absolute() else ROOT / args.plates
    if args.out is None:
        stem = args.plates.stem.replace("_plates", "")
        args.out = ROOT / "docs" / f"{stem}_stills.html"
    pkg = yaml.safe_load(args.plates.read_text())

    cards = []
    for p in pkg["plates"]:
        still = p["still_path"]
        # HTML is under docs/; stills under out/ — use relative from docs
        rel = Path("..") / still
        cites = f"S{p['source_unit_n']}"
        refs = ", ".join(f"<code>{esc(r)}</code>" for r in p.get("reference_images") or [])
        cards.append(
            f"""
<article class="card">
  <h2>{esc(p['id'])} <span class="cite">{esc(cites)}</span> <span class="framing">{esc(p.get('framing',''))}</span></h2>
  <img src="{esc(str(rel))}" alt="{esc(p['id'])}" loading="lazy"/>
  <h3>Stages this phrase (must be literal substring of the unit)</h3>
  <p class="phrase">&ldquo;{esc(p['stages_phrase'])}&rdquo;</p>
  <h3>Description source</h3>
  <p class="desc">{esc(p['description_text'])}</p>
  <h3>Prompt</h3>
  <pre>{esc(p['prompt'])}</pre>
  <p class="meta">refs: {refs} · generator: {esc(p.get('generator',''))} · {esc(p.get('aspect_ratio',''))}</p>
</article>
"""
        )

    skipped = "".join(
        f"<li>S{s['n']} <code>{esc(s['id'])}</code> — {esc(s['reason'])}</li>"
        for s in pkg.get("excluded_units") or []
    )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>{esc(pkg['package_id'])}</title>
<style>
body {{ font-family: ui-sans-serif, system-ui, sans-serif; margin: 1.25rem; background:#0f1115; color:#e8eaed; }}
h1 {{ font-weight:600; }}
.note {{ color:#9aa0a6; max-width:70rem; }}
.card {{ background:#1a1d24; border:1px solid #2a2f3a; border-radius:10px; padding:1rem; margin:1rem 0; max-width:70rem; }}
.card img {{ width:100%; height:auto; border-radius:6px; background:#000; }}
.cite {{ color:#8ab4f8; font-size:0.9rem; font-weight:500; }}
pre {{ white-space:pre-wrap; background:#0f1115; padding:0.75rem; border-radius:6px; font-size:0.85rem; }}
.desc {{ color:#c5c8ce; }}
.phrase {{ color:#81c995; font-style:italic; }}
.framing {{ color:#9aa0a6; font-size:0.85rem; font-weight:400; }}
.meta {{ color:#9aa0a6; font-size:0.85rem; }}
code {{ color:#fdd663; }}
a {{ color:#8ab4f8; }}
</style>
</head>
<body>
<h1>{esc(pkg['package_id'])}</h1>
<p class="note">{esc(pkg.get('notes',''))}
Unit range S{pkg['unit_range'][0]}–S{pkg['unit_range'][1]}.
Prompt source: <strong>{esc(pkg['prompt_source'])}</strong>.
Character refs: <code>{esc(pkg['character_ref_root'])}</code>.
See also <a href="manfred_bible.html">manfred_bible.html</a>.</p>
<h2>Skipped description units</h2>
<ul>{skipped or '<li>none</li>'}</ul>
{''.join(cards)}
</body>
</html>
"""
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(html)
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
