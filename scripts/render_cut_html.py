#!/usr/bin/env python3
"""Render the directed-cut console (shots + sticky director rules).

Mirrors the classification console layout: left = cut decisions, right = D1–D16
from docs/director_rules_catalog.json (same content as the illustrated-audiobook-cut skill).

Usage:
  python3 scripts/render_cut_html.py --cut movie/ch04_fresh_s001-071_cut_v2.yaml
  # → docs/ch04_fresh_s001-071_cut_v2.html (timeline + out derived from --cut)
"""

from __future__ import annotations

import argparse
import html
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def esc(s: str) -> str:
    return html.escape(s or "", quote=True)


def companion(cut_path: Path, override: "Path | None") -> Path:
    """The timeline that belongs to this cut: `…_cut_v2.yaml` → `…_timeline_v2.yaml`."""
    if override is not None:
        return override if override.is_absolute() else ROOT / override
    stem = re.sub(r"_cut(_v\d+)?$", lambda m: f"_timeline{m.group(1) or ''}", cut_path.stem)
    return cut_path.with_name(f"{stem}.yaml")


def rules_pane(catalog: dict) -> str:
    rules_html = []
    for r in catalog["rules"]:
        rules_html.append(
            f'<li class="rule" id="rule-D{esc(r["n"])}">'
            f'<div class="rule-n">D{esc(r["n"])}</div>'
            f'<div class="rule-body">'
            f'<div class="rule-title">{esc(r["title"])}</div>'
            f'<div class="rule-text">{esc(r["text"])}</div>'
            f"</div></li>"
        )
    banned = "".join(f"<li>{esc(b)}</li>" for b in catalog.get("banned") or [])
    plates = "".join(
        f'<li><span class="rule-n inline">R-{esc(p["n"])}</span> '
        f'<b>{esc(p.get("title", ""))}</b> {esc(p["text"])}</li>'
        for p in catalog.get("plate_harvest") or []
    )
    layers = "".join(
        f'<div class="bucket-chip">{esc(L["label"])}</div>'
        for L in catalog.get("layers") or []
    )
    return f'''
    <aside class="rules-pane" aria-label="Director rules">
      <div class="rules-sticky">
        <h2>Director rules</h2>
        <p class="form-line">{esc(catalog["form"])}</p>
        <div class="bucket-row">{layers}</div>
        <ol class="rules-list">
          {"".join(rules_html)}
        </ol>
        <h3>Banned</h3>
        <ul class="banned">{banned}</ul>
        <h3>Plate harvest (inventory)</h3>
        <ul class="banned plate-harvest">{plates}</ul>
        <p class="form-line skill-link">Skill: <code>{esc(catalog.get("skill", ""))}</code></p>
      </div>
    </aside>
    '''


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cut", type=Path, required=True)
    # Companions default off --cut, never off a chapter this script picked: a
    # ch04 cut rendered against ch01 defaults silently overwrites ch01's
    # console with ch04's shots, and nothing downstream would notice.
    ap.add_argument("--timeline", type=Path, help="default: <cut>_timeline<ver>.yaml")
    ap.add_argument(
        "--rules", type=Path, default=ROOT / "docs" / "director_rules_catalog.json"
    )
    ap.add_argument("--out", type=Path, help="default: docs/<cut stem>.html")
    args = ap.parse_args()

    cut_path = args.cut if args.cut.is_absolute() else ROOT / args.cut
    timeline_path = companion(cut_path, args.timeline)
    rules_path = args.rules if args.rules.is_absolute() else ROOT / args.rules
    out_path = (
        (args.out if args.out.is_absolute() else ROOT / args.out)
        if args.out
        else ROOT / "docs" / f"{cut_path.stem}.html"
    )

    cut = yaml.safe_load(cut_path.read_text())
    catalog = json.loads(rules_path.read_text())
    timeline = (
        yaml.safe_load(timeline_path.read_text()) if timeline_path.is_file() else {}
    )
    # Prefer resolved timeline shots (absolute times); fall back to cut YAML.
    shots = timeline.get("shots") or cut.get("shots") or []
    brief = timeline.get("scene_brief") or cut.get("scene_brief") or []
    plates_pkg = yaml.safe_load((ROOT / cut["plates"]).read_text())
    plates = {p["id"]: p for p in plates_pkg["plates"]}
    used = {s.get("plate_id") for s in shots}
    unused = [p["id"] for p in plates_pkg["plates"] if p["id"] not in used]

    brief_html = "".join(
        f'<div class="brief">'
        f'<div class="brief-h">Scene {esc(str(b["scene"]))} · '
        f'S{esc(str(b["units"][0]))}–S{esc(str(b["units"][1]))}</div>'
        f'<div class="brief-b">{esc(b["intention"])}</div>'
        f"</div>"
        for b in brief
    )

    sound_beds = timeline.get("sound_beds") or []
    sound_hits = timeline.get("sound_hits") or []
    if not sound_beds and not sound_hits and cut.get("sound"):
        snd_path = ROOT / cut["sound"]
        if snd_path.is_file():
            snd = yaml.safe_load(snd_path.read_text())
            sound_beds = snd.get("beds") or []
            sound_hits = snd.get("hits") or []

    def sound_cards(kind: str, items: list) -> str:
        if not items:
            return f'<p class="unused">No {kind} authored.</p>'
        cards = []
        for i, item in enumerate(items):
            start = item.get("start")
            end = item.get("end")
            if kind == "beds" and isinstance(start, (int, float)) and isinstance(end, (int, float)):
                timing = f"{start:.2f}s–{end:.2f}s"
                span = f"S{item.get('from_spoken')}→S{item.get('through_spoken')}"
            elif isinstance(start, (int, float)):
                timing = f"@{start:.2f}s"
                span = f"S{item.get('at_spoken')}"
            else:
                timing = (
                    f"S{item.get('from_spoken')}→S{item.get('through_spoken')}"
                    if "from_spoken" in item
                    else f"S{item.get('at_spoken')}"
                )
                span = item.get("path", "")
            level = item.get("level_db")
            level_s = f"{level} dB" if level is not None else ""
            cards.append(
                f'''
<article class="card sound-card" id="{kind}-{i:02d}">
  <div class="card-head">
    <span class="shot-n">{esc(kind[:-1] if kind.endswith("s") else kind)}</span>
    <code class="plate-id">{esc(item.get("id", ""))}</code>
    <span class="timing">{esc(timing)}</span>
    <span class="spans">{esc(span)} · {esc(level_s)}</span>
  </div>
  <div class="why-label">Why</div>
  <p class="why">{esc(item.get("why", ""))}</p>
  <p class="phrase">{esc(item.get("path", ""))}</p>
</article>
'''
            )
        return "".join(cards)

    cards = []
    for i, sh in enumerate(shots):
        pid = sh["plate_id"]
        p = plates.get(pid) or {}
        still = sh.get("plate") or p.get("still_path", "")
        rel = Path("..") / still if still else ""
        spans = sh.get("spans_spoken_units")
        if spans is None:
            spans = list(
                range(sh.get("from_spoken", 0), sh.get("through_spoken", 0) + 1)
            )
        span_s = ", ".join(f"S{n}" for n in spans)
        start = sh.get("start")
        secs = sh.get("seconds")
        timing = (
            f"{start:.2f}s · {secs:.2f}s hold"
            if isinstance(start, (int, float)) and isinstance(secs, (int, float))
            else f"S{sh.get('from_spoken')}→S{sh.get('through_spoken')}"
        )
        img = (
            f'<img src="{esc(str(rel))}" alt="{esc(pid)}" loading="lazy"/>'
            if still
            else ""
        )
        cards.append(
            f'''
<article class="card" id="shot-{i:02d}">
  <div class="card-head">
    <span class="shot-n">#{i:02d}</span>
    <code class="plate-id">{esc(pid)}</code>
    <span class="timing">{esc(timing)}</span>
    <span class="spans">{esc(span_s)}</span>
  </div>
  {img}
  <div class="why-label">Why</div>
  <p class="why">{esc(sh.get("why", ""))}</p>
  <p class="phrase">stages: &ldquo;{esc(sh.get("stages_phrase") or p.get("stages_phrase", ""))}&rdquo;</p>
</article>
'''
        )

    unused_html = (
        ", ".join(f"<code>{esc(u)}</code>" for u in unused) if unused else "none"
    )
    total = timeline.get("total_seconds")
    n_beds = len(sound_beds)
    n_hits = len(sound_hits)
    stats = (
        f"{len(shots)} directed shots · inventory {len(plates)} · "
        f"{len(unused)} unused · {n_beds} beds · {n_hits} hits"
        + (f" · VO {total:.1f}s" if isinstance(total, (int, float)) else "")
    )

    page = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>Accelerando5 — cut console</title>
<style>
  :root {{
    --bg: #0f1115; --ink: #e8e6e1; --muted: #8b909a; --line: rgba(255,255,255,0.08);
    --panel: #12151c; --accent: #8ab4f8; --why: #81c995;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font: 15px/1.55 ui-sans-serif, system-ui, sans-serif;
    background: var(--bg); color: var(--ink);
  }}
  .shell {{ display: flex; min-height: 100vh; width: 100%; }}
  .main {{
    flex: 1 1 auto; min-width: 16rem;
    padding: 1.25rem 1rem 3rem; overflow-x: auto;
  }}
  .splitter {{
    flex: 0 0 6px; cursor: col-resize; background: #1a1f2a;
    border-left: 1px solid var(--line); border-right: 1px solid var(--line);
    position: relative; z-index: 5; touch-action: none;
  }}
  .splitter:hover, .splitter.dragging {{ background: #3b82f6; }}
  body.resizing {{ cursor: col-resize; user-select: none; }}
  header {{ margin: 0 0 1rem; }}
  h1 {{
    font: 600 1.3rem/1.25 ui-sans-serif, system-ui, sans-serif;
    margin: 0 0 0.35rem; letter-spacing: -0.02em;
  }}
  .lede {{ font-size: 0.86rem; color: var(--muted); margin: 0 0 0.75rem; }}
  .stats {{
    font-size: 0.76rem; color: var(--muted); margin: 0 0 1rem;
    padding-bottom: 0.75rem; border-bottom: 1px solid var(--line);
  }}
  .brief {{
    background: var(--panel); border: 1px solid var(--line);
    border-radius: 8px; padding: 0.75rem 1rem; margin: 0 0 0.65rem;
  }}
  .brief-h {{ font-size: 0.78rem; color: var(--accent); font-weight: 600; margin-bottom: 0.25rem; }}
  .brief-b {{ font-size: 0.9rem; color: #c5c8ce; }}
  .card {{
    background: #1a1d24; border: 1px solid #2a2f3a; border-radius: 10px;
    padding: 1rem; margin: 1rem 0; max-width: 48rem;
  }}
  .card img {{ width: 100%; height: auto; border-radius: 6px; background: #000; margin: 0.6rem 0; }}
  .card-head {{ display: flex; flex-wrap: wrap; gap: 0.5rem; align-items: baseline; }}
  .shot-n {{ color: var(--muted); font-size: 0.8rem; }}
  .plate-id {{ color: #fdd663; font-size: 0.9rem; }}
  .timing {{ color: var(--accent); font-size: 0.85rem; }}
  .spans {{ color: var(--muted); font-size: 0.8rem; }}
  .why-label {{ font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); margin-top: 0.35rem; }}
  .why {{ color: var(--why); margin: 0.2rem 0 0.5rem; }}
  .phrase {{ color: #9aa0a6; font-size: 0.85rem; font-style: italic; margin: 0; }}
  .unused {{ color: var(--muted); font-size: 0.85rem; margin-top: 1.5rem; }}
  a {{ color: var(--accent); }}
  code {{ color: #fdd663; }}

  .rules-pane {{
    flex: 0 0 22rem; max-width: 40vw; background: var(--panel);
    border-left: 1px solid var(--line); padding: 0;
  }}
  .rules-sticky {{
    position: sticky; top: 0;
    max-height: 100vh; overflow-y: auto;
    padding: 1rem 1rem 2rem;
  }}
  .rules-sticky h2 {{
    font: 600 0.95rem/1.3 ui-sans-serif, system-ui, sans-serif;
    margin: 0 0 0.5rem; color: #f8fafc;
  }}
  .rules-sticky h3 {{
    font: 600 0.78rem/1.3 ui-sans-serif, system-ui, sans-serif;
    margin: 1rem 0 0.4rem; color: #cbd5e1; text-transform: uppercase;
    letter-spacing: 0.04em;
  }}
  .form-line {{ font-size: 0.78rem; color: var(--muted); margin: 0 0 0.75rem; }}
  .skill-link {{ margin-top: 1rem; word-break: break-all; }}
  .bucket-row {{ display: flex; flex-direction: column; gap: 0.35rem; margin-bottom: 0.85rem; }}
  .bucket-chip {{
    font-size: 0.72rem; color: #cbd5e1; background: #1a1f2a;
    border: 1px solid var(--line); border-radius: 6px; padding: 0.35rem 0.5rem;
  }}
  .rules-list {{ list-style: none; margin: 0; padding: 0; }}
  .rule {{
    display: flex; gap: 0.55rem; margin: 0 0 0.75rem;
    padding-bottom: 0.75rem; border-bottom: 1px solid var(--line);
  }}
  .rule-n {{
    flex: 0 0 auto; font: 700 0.72rem/1 ui-sans-serif, system-ui, sans-serif;
    color: #f8fafc; background: #334155; border-radius: 4px;
    padding: 0.28rem 0.4rem; height: fit-content;
  }}
  .rule-n.inline {{ display: inline-block; margin-right: 0.25rem; }}
  .rule-title {{ font: 600 0.82rem/1.3 ui-sans-serif, system-ui, sans-serif; margin-bottom: 0.2rem; }}
  .rule-text {{ font-size: 0.78rem; color: #cbd5e1; }}
  .banned {{ margin: 0; padding-left: 1.1rem; font-size: 0.75rem; color: #fca5a5; }}
  .plate-harvest {{ color: #94a3b8; }}
  @media (max-width: 900px) {{
    .shell {{ flex-direction: column; }}
    .rules-pane {{ flex: none; max-width: none; border-left: none; border-top: 1px solid var(--line); }}
    .rules-sticky {{ position: relative; max-height: none; }}
    .splitter {{ display: none; }}
  }}
</style>
</head>
<body>
<div class="shell">
  <div class="main">
    <header>
      <h1>Cut console · S{cut["unit_range"][0]}–S{cut["unit_range"][1]}</h1>
      <p class="lede">
        Left: directed shots + <em>why</em> + sound beds/hits. Right: director rules <strong>D1–D16</strong> (sticky).
        Source cut: <code>{esc(str(cut_path.relative_to(ROOT)))}</code>.
        Stills inventory: <a href="ch01_units_1-37_stills.html">stills.html</a> ·
        Classification: <a href="ch01_buckets_color.html">buckets</a>.
      </p>
      <p class="stats">{esc(stats)}</p>
    </header>
    <h2 style="font-size:0.95rem;margin:0 0 0.5rem">Scene brief</h2>
    {brief_html}
    <h2 style="font-size:0.95rem;margin:1.25rem 0 0.25rem">Sound · place beds</h2>
    {sound_cards("beds", sound_beds)}
    <h2 style="font-size:0.95rem;margin:1.25rem 0 0.25rem">Sound · accent hits</h2>
    {sound_cards("hits", sound_hits)}
    <h2 style="font-size:0.95rem;margin:1.25rem 0 0.25rem">Shots</h2>
    {"".join(cards)}
    <p class="unused"><strong>Unused inventory</strong> (OK by D1): {unused_html}</p>
  </div>
  <div class="splitter" id="splitter" role="separator" aria-orientation="vertical" aria-label="Resize panes"></div>
  {rules_pane(catalog)}
</div>
<script>
(function () {{
  const shell = document.querySelector(".shell");
  const pane = document.querySelector(".rules-pane");
  const splitter = document.getElementById("splitter");
  if (!shell || !pane || !splitter) return;
  const KEY = "a5-cut-rules-pane-px";
  const saved = localStorage.getItem(KEY);
  if (saved) pane.style.flex = "0 0 " + saved + "px";
  let dragging = false;
  splitter.addEventListener("pointerdown", (e) => {{
    dragging = true;
    splitter.classList.add("dragging");
    document.body.classList.add("resizing");
    splitter.setPointerCapture(e.pointerId);
  }});
  splitter.addEventListener("pointermove", (e) => {{
    if (!dragging) return;
    const rect = shell.getBoundingClientRect();
    const px = Math.min(Math.max(rect.right - e.clientX, 220), rect.width * 0.55);
    pane.style.flex = "0 0 " + px + "px";
  }});
  function endDrag(e) {{
    if (!dragging) return;
    dragging = false;
    splitter.classList.remove("dragging");
    document.body.classList.remove("resizing");
    const w = pane.getBoundingClientRect().width;
    localStorage.setItem(KEY, String(Math.round(w)));
  }}
  splitter.addEventListener("pointerup", endDrag);
  splitter.addEventListener("pointercancel", endDrag);
}})();
</script>
</body>
</html>
'''
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(page)
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
