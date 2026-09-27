#!/usr/bin/env python3
"""Render review console: script (left) + numbered classification rules (right)."""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from accelerando5.cite import assign_cites, source_line  # noqa: E402

BUCKET_LABEL = {
    "dialog": "DIALOG → audio",
    "narration": "NARRATION → audio",
    "description": "DESCRIPTION ONLY → never audio",
}


def reason_for_column(u: dict) -> str:
    bucket = u.get("bucket")
    reason = (u.get("reason") or "").strip()
    if bucket == "dialog":
        return reason or "In-world character speech — must be heard."
    if bucket == "narration":
        return f"Why narration: {reason}" if reason else "Why narration: load-bearing for the listener."
    if bucket == "description":
        return (
            f"Why description only: {reason}"
            if reason
            else "Why description only: picture / non-critical texture."
        )
    return reason


def rules_sidebar(catalog: dict) -> str:
    rules_html = []
    for r in catalog["rules"]:
        cls = r.get("class")
        cls_html = (
            f'<div class="rule-class">{html.escape(cls)}</div>' if cls else ""
        )
        rules_html.append(
            f'<li class="rule" id="rule-{html.escape(r["n"])}">'
            f'<div class="rule-n">R{html.escape(r["n"])}</div>'
            f'<div class="rule-body">'
            f'<div class="rule-title">{html.escape(r["title"])}</div>'
            f'{cls_html}'
            f'<div class="rule-text">{html.escape(r["text"])}</div>'
            f'<div class="rule-bucket">→ {html.escape(r["bucket"])}</div>'
            f"</div></li>"
        )
    banned = "".join(f"<li>{html.escape(b)}</li>" for b in catalog.get("banned") or [])
    buckets = "".join(
        f'<div class="bucket-chip {"audio" if b["audio"] else "silent"}">'
        f'<code>{html.escape(b["id"])}</code> — {html.escape(b["label"])}'
        f"</div>"
        for b in catalog["buckets"]
    )
    return f'''
    <aside class="rules-pane" aria-label="Classification rules">
      <div class="rules-sticky">
        <h2>Classification rules</h2>
        <p class="form-line">{html.escape(catalog["form"])}</p>
        <div class="bucket-row">{buckets}</div>
        <ol class="rules-list">
          {"".join(rules_html)}
        </ol>
        <h3>Banned</h3>
        <ul class="banned">{banned}</ul>
      </div>
    </aside>
    '''


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("yaml_path", type=Path)
    # Derived from the buckets file, never defaulted to ch01: rendering ch05
    # used to overwrite ch01's review console, and the console still looked fine.
    ap.add_argument("--out", type=Path, help="default: docs/ch{NN}_buckets_color.html")
    ap.add_argument(
        "--rules", type=Path, default=ROOT / "docs" / "rules_catalog.json"
    )
    args = ap.parse_args()
    if args.out is None:
        chapter = re.search(r"ch(\d{2})", args.yaml_path.name)
        if not chapter:
            raise SystemExit(f"cannot derive --out from {args.yaml_path.name}; pass --out")
        args.out = ROOT / "docs" / f"ch{chapter.group(1)}_buckets_color.html"
    doc = yaml.safe_load(args.yaml_path.read_text())
    catalog = json.loads(args.rules.read_text())
    units = doc["units"]
    stats = doc.get("stats") or {}
    words = stats.get("words") or {}

    # Authoritative cite = chapter sentence number S{n}. See cite.py.
    cites = assign_cites(units)
    rows = []
    for ref_n, (u, cite) in enumerate(zip(units, cites), start=1):
        bucket = u["bucket"]
        text = u["text"]
        src = source_line(u)
        unit_id = html.escape(u.get("id") or f"u{ref_n}")
        cite_esc = html.escape(cite)
        anchor = html.escape(cite)
        if text.strip() == "* * *":
            rows.append(
                f'<tr class="break-row" id="{anchor}" data-cite="{cite_esc}" '
                f'data-src="{src}" data-unit="{unit_id}">'
                f'<td colspan="2">'
                f'<div class="break-bar">'
                f'<span class="cite" title="Cite this as {cite_esc}">{cite_esc}</span>'
                f'<span class="src-line" title="Novel source line (metadata)">src:{src}</span>'
                f'<span class="unit-id" title="YAML unit id">{unit_id}</span>'
                f'<hr class="break"/>'
                f'<span class="break-label">scene break · description</span>'
                f"</div></td></tr>"
            )
            continue
        label = BUCKET_LABEL[bucket]
        reason = reason_for_column(u)
        review = ' <span class="review">needs review</span>' if u.get("needs_review") else ""
        rows.append(
            f'<tr class="row {bucket}" id="{anchor}" data-cite="{cite_esc}" '
            f'data-src="{src}" data-unit="{unit_id}">'
            f'<td class="text">'
            f'<div class="meta">'
            f'<span class="cite" title="Cite this as {cite_esc}">{cite_esc}</span>'
            f'<span class="src-line" title="Novel source line (metadata)">src:{src}</span>'
            f'<span class="unit-id" title="YAML unit id">{unit_id}</span>'
            f'<span class="tag">{label}</span>'
            f"{review}"
            f"</div>"
            f'<div class="body">{html.escape(text)}</div>'
            f"</td>"
            f'<td class="why">'
            f'<div class="why-label">Reason · {cite_esc}</div>'
            f'<div class="why-body">{html.escape(reason)}</div>'
            f"</td>"
            f"</tr>"
        )

    page = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>Accelerando5 — classification console</title>
<style>
  :root {{
    --bg: #0f1115; --ink: #e8e6e1; --muted: #8b909a; --line: rgba(255,255,255,0.08);
    --panel: #12151c; --panel2: #151821;
    --dialog: #60a5fa; --dialog-bg: rgba(59,130,246,0.14);
    --narration: #c084fc; --narration-bg: rgba(168,85,247,0.14);
    --description: #94a3b8; --description-bg: rgba(100,116,139,0.12);
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; font: 15px/1.55 "Iowan Old Style", "Palatino Linotype", Palatino, Georgia, serif;
    background: var(--bg); color: var(--ink);
  }}
  .shell {{
    display: flex;
    min-height: 100vh;
    width: 100%;
  }}
  .main {{
    flex: 1 1 auto;
    min-width: 16rem;
    padding: 1.25rem 1rem 3rem;
    overflow-x: auto;
  }}
  .splitter {{
    flex: 0 0 6px;
    cursor: col-resize;
    background: #1a1f2a;
    border-left: 1px solid var(--line);
    border-right: 1px solid var(--line);
    position: relative;
    z-index: 5;
    touch-action: none;
  }}
  .splitter:hover, .splitter.dragging {{
    background: #3b82f6;
  }}
  .splitter::after {{
    content: "";
    position: absolute; top: 50%; left: 50%;
    transform: translate(-50%, -50%);
    width: 2px; height: 2.5rem;
    border-radius: 2px;
    background: rgba(255,255,255,0.35);
  }}
  body.resizing {{ cursor: col-resize; user-select: none; }}
  body.resizing iframe, body.resizing * {{ cursor: col-resize !important; }}
  header {{ max-width: none; margin: 0 auto 1rem; }}
  h1 {{
    font: 600 1.3rem/1.25 ui-sans-serif, system-ui, sans-serif;
    margin: 0 0 0.35rem; letter-spacing: -0.02em;
  }}
  .lede {{
    font: 0.86rem/1.45 ui-sans-serif, system-ui, sans-serif;
    color: var(--muted); margin: 0 0 0.75rem;
  }}
  .legend {{
    display: flex; flex-wrap: wrap; gap: 0.4rem; margin-bottom: 0.65rem;
    font-family: ui-sans-serif, system-ui, sans-serif;
  }}
  .legend span {{ padding: 0.25rem 0.55rem; border-radius: 999px; font-size: 0.72rem; }}
  .legend .d {{ background: var(--dialog-bg); color: var(--dialog); }}
  .legend .n {{ background: var(--narration-bg); color: var(--narration); }}
  .legend .s {{ background: var(--description-bg); color: var(--description); }}
  .stats {{
    font: 0.76rem/1.4 ui-sans-serif, system-ui, sans-serif; color: var(--muted);
    margin: 0 0 1rem; padding-bottom: 0.75rem; border-bottom: 1px solid var(--line);
  }}
  table {{
    width: 100%; margin: 0 auto;
    border-collapse: collapse; table-layout: fixed;
  }}
  col.text-col {{ width: 58%; }}
  col.why-col {{ width: 42%; }}
  thead th {{
    position: sticky; top: 0; z-index: 1;
    font: 600 0.7rem/1 ui-sans-serif, system-ui, sans-serif;
    text-transform: uppercase; letter-spacing: 0.07em;
    color: var(--muted); text-align: left;
    padding: 0.6rem 0.75rem; background: var(--panel2);
    border-bottom: 1px solid var(--line);
  }}
  tr.row td {{
    vertical-align: top; padding: 0.7rem 0.75rem;
    border-bottom: 1px solid var(--line);
  }}
  tr.dialog td.text {{ background: var(--dialog-bg); border-left: 3px solid var(--dialog); }}
  tr.narration td.text {{ background: var(--narration-bg); border-left: 3px solid var(--narration); }}
  tr.description td.text {{ background: var(--description-bg); border-left: 3px solid var(--description); }}
  tr.row td.why {{
    background: var(--panel);
    font-family: ui-sans-serif, system-ui, sans-serif;
    font-size: 0.8rem; line-height: 1.4; color: #c8cdd6;
  }}
  .meta {{
    display: flex; flex-wrap: wrap; gap: 0.35rem; align-items: center;
    margin-bottom: 0.3rem;
    font-family: ui-sans-serif, system-ui, sans-serif; font-size: 0.66rem;
  }}
  .cite {{
    font-weight: 700; font-variant-numeric: tabular-nums;
    color: #f8fafc; background: #1e2430;
    padding: 0.08rem 0.35rem; border-radius: 4px;
    letter-spacing: 0.02em;
  }}
  .src-line, .unit-id {{
    color: var(--muted); font-variant-numeric: tabular-nums; opacity: 0.75;
  }}
  tr.row.flash td.text {{ outline: 2px solid #fbbf24; outline-offset: -2px; }}
  .jump-row {{
    display: flex; gap: 0.4rem; align-items: center; margin: 0 0 0.85rem;
    font-family: ui-sans-serif, system-ui, sans-serif;
  }}
  .jump-row label {{ font-size: 0.72rem; color: var(--muted); }}
  .jump-row input {{
    width: 7.5rem; padding: 0.28rem 0.4rem; border-radius: 4px;
    border: 1px solid var(--line); background: #0c0e13; color: #e2e8f0;
    font: 0.8rem/1.2 ui-monospace, SFMono-Regular, Menlo, monospace;
  }}
  .jump-row button {{
    padding: 0.28rem 0.55rem; border-radius: 4px; border: 1px solid var(--line);
    background: #1e2430; color: #e2e8f0; font-size: 0.72rem; cursor: pointer;
  }}
  .jump-row .jump-err {{ font-size: 0.7rem; color: #f87171; }}
  .tag {{ font-weight: 700; letter-spacing: 0.04em; }}
  tr.dialog .tag {{ color: var(--dialog); }}
  tr.narration .tag {{ color: var(--narration); }}
  tr.description .tag {{ color: var(--description); }}
  .review {{
    color: #fbbf24; border: 1px solid rgba(251,191,36,0.35);
    padding: 0.05rem 0.3rem; border-radius: 999px;
  }}
  .body {{ white-space: pre-wrap; }}
  .why-label {{
    font-size: 0.62rem; text-transform: uppercase; letter-spacing: 0.06em;
    color: var(--muted); margin-bottom: 0.2rem; font-weight: 600;
  }}
  tr.narration .why-label {{ color: #d8b4fe; }}
  tr.description .why-label {{ color: #cbd5e1; }}
  tr.break-row td {{ padding: 0.55rem 0.75rem; border: 0; background: transparent; }}
  .break-bar {{
    display: flex; align-items: center; gap: 0.65rem;
    font-family: ui-sans-serif, system-ui, sans-serif; font-size: 0.7rem;
    color: var(--muted);
  }}
  .break-label {{ text-transform: uppercase; letter-spacing: 0.08em; white-space: nowrap; }}
  hr.break {{ flex: 1; border: 0; border-top: 1px solid var(--line); margin: 0; }}

  /* Right rules pane — default 1/3 screen; drag splitter to resize */
  .rules-pane {{
    flex: 0 0 33.333vw;
    width: 33.333vw;
    max-width: 70vw;
    min-width: 14rem;
    background: #0c0e13;
    border-left: 0;
  }}
  .rules-sticky {{
    position: sticky; top: 0;
    max-height: 100vh; overflow: auto;
    padding: 1rem 0.9rem 2rem;
    font-family: ui-sans-serif, system-ui, sans-serif;
  }}
  .rules-sticky h2 {{
    margin: 0 0 0.4rem; font-size: 0.95rem; font-weight: 700;
    letter-spacing: -0.01em;
  }}
  .rules-sticky h3 {{
    margin: 1rem 0 0.35rem; font-size: 0.7rem; text-transform: uppercase;
    letter-spacing: 0.08em; color: var(--muted); font-weight: 600;
  }}
  .form-line {{
    margin: 0 0 0.75rem; font-size: 0.78rem; line-height: 1.4; color: #b6bcc8;
  }}
  .bucket-row {{ display: flex; flex-direction: column; gap: 0.35rem; margin-bottom: 0.9rem; }}
  .bucket-chip {{
    font-size: 0.72rem; padding: 0.35rem 0.45rem; border-radius: 6px;
    background: #151821; color: #c8cdd6;
  }}
  .bucket-chip.audio {{ border-left: 3px solid var(--narration); }}
  .bucket-chip.silent {{ border-left: 3px solid var(--description); }}
  .bucket-chip code {{ color: #e2e8f0; }}
  .rules-list {{ list-style: none; margin: 0; padding: 0; }}
  .rule {{
    display: grid; grid-template-columns: 2.4rem 1fr; gap: 0.45rem;
    padding: 0.55rem 0; border-top: 1px solid var(--line);
  }}
  .rule-n {{
    font-weight: 800; font-size: 0.78rem; color: #f8fafc;
    font-variant-numeric: tabular-nums;
  }}
  .rule-title {{ font-size: 0.78rem; font-weight: 700; margin-bottom: 0.15rem; }}
  .rule-class {{
    font-size: 0.65rem; color: #fbbf24; margin-bottom: 0.2rem;
    word-break: break-all;
  }}
  .rule-text {{ font-size: 0.72rem; line-height: 1.35; color: #b6bcc8; }}
  .rule-bucket {{
    margin-top: 0.25rem; font-size: 0.65rem; color: var(--muted);
    text-transform: uppercase; letter-spacing: 0.04em;
  }}
  .banned {{
    margin: 0; padding-left: 1rem; font-size: 0.7rem; color: #9aa3b2; line-height: 1.4;
  }}
  @media (max-width: 720px) {{
    .shell {{ flex-direction: column; }}
    .splitter {{ display: none; }}
    .rules-pane {{
      flex: none !important; width: 100% !important;
      border-top: 1px solid var(--line);
    }}
    .rules-sticky {{ position: relative; max-height: none; }}
  }}
</style>
</head>
<body>
  <div class="shell" id="shell">
    <div class="main" id="main">
      <header>
        <h1>Chapter 1 — classification console</h1>
        <p class="lede">
          Left: source + per-unit reason. Right: rules <strong style="color:#f8fafc">R1–R5</strong> (sticky).
          Cite by <strong style="color:#f8fafc">sentence number</strong>
          (<code style="color:#9aa3b2">S11</code> or <code style="color:#9aa3b2">11</code> —
          words between full stops / quote spans, chapter order).
          <code style="color:#9aa3b2">src:N</code> is file metadata only.
          Cite rules as <strong style="color:#f8fafc">R3a</strong>.
        </p>
        <div class="legend">
          <span class="d">dialog — {words.get("dialog", 0)} words</span>
          <span class="n">narration — {words.get("narration", 0)} words</span>
          <span class="s">description — {words.get("description", 0)} words</span>
        </div>
        <p class="stats">units: {stats.get("units")} · needs_review: {stats.get("needs_review")} · version: {doc.get("version")}</p>
        <div class="jump-row">
          <label for="jump">Go to</label>
          <input id="jump" type="text" placeholder="S11" spellcheck="false" autocomplete="off"/>
          <button type="button" id="jump-btn">Jump</button>
          <span class="jump-err" id="jump-err" hidden></span>
        </div>
      </header>
      <table>
        <colgroup><col class="text-col"/><col class="why-col"/></colgroup>
        <thead>
          <tr>
            <th>S · src · unit · text</th>
            <th>Reason</th>
          </tr>
        </thead>
        <tbody>
          {"".join(rows)}
        </tbody>
      </table>
    </div>
    <div class="splitter" id="splitter" role="separator" aria-orientation="vertical"
         aria-label="Resize rules pane" title="Drag to resize"></div>
    {rules_sidebar(catalog)}
  </div>
  <script>
  (function () {{
    const shell = document.getElementById('shell');
    const pane = document.querySelector('.rules-pane');
    const splitter = document.getElementById('splitter');
    if (shell && pane && splitter) {{
      const KEY = 'a5.rulesPanePx';
      const minPane = 224;
      const minMain = 256;
      function applyWidth(px) {{
        const maxPane = Math.max(minPane, window.innerWidth - minMain);
        const w = Math.min(maxPane, Math.max(minPane, px));
        pane.style.flex = '0 0 ' + w + 'px';
        pane.style.width = w + 'px';
        try {{ localStorage.setItem(KEY, String(Math.round(w))); }} catch (e) {{}}
      }}
      let start = Math.round(window.innerWidth / 3);
      try {{
        const saved = parseInt(localStorage.getItem(KEY) || '', 10);
        if (saved) start = saved;
      }} catch (e) {{}}
      applyWidth(start);
      let dragging = false;
      function onMove(clientX) {{
        if (!dragging) return;
        applyWidth(window.innerWidth - clientX);
      }}
      splitter.addEventListener('pointerdown', (e) => {{
        dragging = true;
        splitter.classList.add('dragging');
        document.body.classList.add('resizing');
        splitter.setPointerCapture(e.pointerId);
        e.preventDefault();
      }});
      splitter.addEventListener('pointermove', (e) => onMove(e.clientX));
      function endDrag(e) {{
        if (!dragging) return;
        dragging = false;
        splitter.classList.remove('dragging');
        document.body.classList.remove('resizing');
        try {{ splitter.releasePointerCapture(e.pointerId); }} catch (err) {{}}
      }}
      splitter.addEventListener('pointerup', endDrag);
      splitter.addEventListener('pointercancel', endDrag);
      window.addEventListener('resize', () => applyWidth(pane.getBoundingClientRect().width));
    }}

    function normCite(raw) {{
      let t = (raw || '').trim();
      if (!t) return '';
      if (/^#\\d+$/.test(t)) t = t.slice(1);
      if (/^\\d+$/.test(t)) t = 'S' + t;
      if (/^s\\d+$/.test(t)) t = 'S' + t.slice(1);
      return t;
    }}
    function jumpTo(raw) {{
      const err = document.getElementById('jump-err');
      const cite = normCite(raw);
      err.hidden = true;
      if (!cite) return;
      const el = document.getElementById(cite);
      if (!el) {{
        err.textContent = 'not found: ' + cite;
        err.hidden = false;
        return;
      }}
      document.querySelectorAll('tr.row.flash').forEach((r) => r.classList.remove('flash'));
      el.classList.add('flash');
      el.scrollIntoView({{ block: 'center', behavior: 'smooth' }});
      history.replaceState(null, '', '#' + encodeURIComponent(cite));
    }}
    const jumpInput = document.getElementById('jump');
    const jumpBtn = document.getElementById('jump-btn');
    if (jumpBtn && jumpInput) {{
      jumpBtn.addEventListener('click', () => jumpTo(jumpInput.value));
      jumpInput.addEventListener('keydown', (e) => {{
        if (e.key === 'Enter') jumpTo(jumpInput.value);
      }});
    }}
    if (location.hash) {{
      jumpTo(decodeURIComponent(location.hash.slice(1)));
    }}
  }})();
  </script>
</body>
</html>
'''
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(page)
    print(f"wrote {args.out} rows={len(units)} rules={len(catalog['rules'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
