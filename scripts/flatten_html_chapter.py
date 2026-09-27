#!/usr/bin/env python3
"""Flatten a published HTML chapter into the line contract segmentation expects.

One paragraph, heading, table row, dateline, or figure-label per line — the
same shape as a line of source/accelerando.txt. Navigation, style, and SVG
geometry are dropped. Words on a device screen (a vote card, a message, a
chart's own labels) stay, because they are text the judge has to see.

Usage:
  python3 scripts/flatten_html_chapter.py --html chapter-1.html --out source/chapter-1.txt
"""

from __future__ import annotations

import argparse
import re
from html.parser import HTMLParser
from pathlib import Path

BLOCK = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "pre"}
SKIP = {"nav", "script", "style"}


def _clean(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"(\S)·(\S)", r"\1 · \2", text)


class _Flatten(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self.parts: list[str] = []
        self.cells: list[str] = []
        self.in_row = False
        self.skip_depth = 0
        self.in_svg = 0
        self.svg_parts: list[str] = []
        self.stack: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        classes = dict(attrs).get("class") or ""
        if tag in SKIP:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if tag == "svg":
            self.in_svg += 1
            self.svg_parts = []
            return
        if self.in_svg:
            return
        if tag == "br":
            self.parts.append(" ")
            return
        if tag == "tr":
            self._flush_loose()
            self.in_row = True
            self.cells = []
            self.parts = []
        elif tag in ("td", "th") and self.in_row:
            self._close_cell()
        elif tag in BLOCK:
            self._flush_loose()
        self.stack.append((tag, classes))

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIP and self.skip_depth:
            self.skip_depth -= 1
            return
        if self.skip_depth:
            return
        if tag == "svg" and self.in_svg:
            self.in_svg -= 1
            label = _clean(" ".join(self.svg_parts))
            self.svg_parts = []
            if label:
                self.lines.append(label)
            return
        if self.in_svg:
            return
        classes = ""
        if self.stack and self.stack[-1][0] == tag:
            classes = self.stack.pop()[1]
        if tag in ("td", "th") and self.in_row:
            self._close_cell()
        elif tag == "tr" and self.in_row:
            self._close_cell()
            line = " | ".join(self.cells)
            self.cells = []
            self.in_row = False
            self.parts = []
            if line:
                self.lines.append(line)
        elif tag in BLOCK or (tag == "div" and "dateline" in classes):
            self._emit(self.parts)
            self.parts = []

    def handle_data(self, data: str) -> None:
        if self.skip_depth:
            return
        if self.in_svg:
            self.svg_parts.append(data)
            return
        self.parts.append(data)

    def _close_cell(self) -> None:
        text = _clean("".join(self.parts))
        self.parts = []
        if text:
            self.cells.append(text)

    def _emit(self, parts: list[str]) -> None:
        text = _clean("".join(parts))
        if not text or re.fullmatch(r"Chapter \d+", text):
            return
        self.lines.append(text)

    def _flush_loose(self) -> None:
        """Text sitting directly in a block, before a nested block starts."""
        if self.in_row:
            return
        self._emit(self.parts)
        self.parts = []


def extract_document(html: str) -> str:
    """Inner HTML of the story page, or the whole document if it has none."""
    match = re.search(r'<div class="document-page"[^>]*>', html)
    if not match:
        return html
    start = match.end()
    depth = 1
    for found in re.finditer(r"<div\b|</div>", html[start:], flags=re.I):
        depth += -1 if found.group(0).startswith("</") else 1
        if depth == 0:
            return html[start : start + found.start()]
    return html[start:]


def flatten_html(html: str) -> str:
    parser = _Flatten()
    parser.feed(extract_document(html))
    parser._flush_loose()
    return "\n".join(parser.lines) + ("\n" if parser.lines else "")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--html", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    text = flatten_html(args.html.read_text(encoding="utf-8"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(f"wrote {args.out} lines={text.count(chr(10))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
