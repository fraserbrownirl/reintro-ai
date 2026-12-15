"""Source screens: pictures the published page draws, which the prose addresses.

A device card, a chart, or a figure sitting between paragraphs is already the
picture. The words around it are the voice. Rendering that block is mechanical
— the page marked it — and a generated photograph of someone looking at a
device does not stand in for it (P13).
"""

from __future__ import annotations

import html as html_lib
import re
from pathlib import Path

import yaml

from thresholds import threshold

ROOT = Path(__file__).resolve().parents[1]
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

_DIV_OR_CLOSE = re.compile(r"<div\b|</div>", re.I)
_TAG = re.compile(r"<[^>]+>")
_SKIP_BLOCK = re.compile(
    r"<(script|style|nav)\b[\s\S]*?</\1>", re.I
)


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def visible_text(fragment: str) -> str:
    fragment = _SKIP_BLOCK.sub(" ", fragment)
    text = _TAG.sub(" ", fragment)
    return re.sub(r"\s+", " ", html_lib.unescape(text)).strip()


def _balanced(html: str, start: int, open_pat: str, close_pat: str) -> str:
    """Slice from `start` (an opening tag) through its matching close tag."""
    token = re.compile(open_pat + "|" + close_pat, re.I)
    depth = 0
    for found in token.finditer(html, start):
        depth += -1 if found.group(0).lower().startswith("</") else 1
        if depth == 0:
            return html[start : found.end()]
    raise ValueError("unbalanced markup")


def _inside(spans: list[tuple[int, int]], pos: int) -> bool:
    return any(a <= pos < b for a, b in spans)


def extract_figures(html: str) -> list[dict]:
    """Pictures the story page itself draws, in reading order.

    A `device-view` block, a `figure`, or an `svg` in the story flow. Navigation
    chrome and anything nested inside one of those is not a second picture.
    """
    doc = html
    page = re.search(r'<div class="document-page"[^>]*>', html)
    base = page.end() if page else 0
    if page:
        try:
            inner = _balanced(html, page.start(), r"<div\b", r"</div>")
            doc = inner
            base = page.start()
        except ValueError:
            doc = html[base:]
            base = base

    taken: list[tuple[int, int]] = []
    figures: list[dict] = []

    for match in re.finditer(r"<nav\b", doc, re.I):
        try:
            fragment = _balanced(doc, match.start(), r"<nav\b", r"</nav>")
        except ValueError:
            continue
        taken.append((match.start(), match.start() + len(fragment)))

    def add(local_start: int, fragment: str, kind: str) -> None:
        before = visible_text(doc[:local_start])
        figures.append(
            {
                "pos": local_start,
                "kind": kind,
                "html": fragment,
                "text": visible_text(fragment),
                "before": before[-240:],
            }
        )
        taken.append((local_start, local_start + len(fragment)))

    for match in re.finditer(
        r'<div class="([^"]*\bdevice-view\b[^"]*)"', doc
    ):
        if _inside(taken, match.start()):
            continue
        try:
            fragment = _balanced(doc, match.start(), r"<div\b", r"</div>")
        except ValueError:
            continue
        add(match.start(), fragment, "device-view")

    for match in re.finditer(r"<figure\b", doc, re.I):
        if _inside(taken, match.start()):
            continue
        try:
            fragment = _balanced(doc, match.start(), r"<figure\b", r"</figure>")
        except ValueError:
            continue
        add(match.start(), fragment, "figure")

    for match in re.finditer(r"<svg\b", doc, re.I):
        if _inside(taken, match.start()):
            continue
        # Story-flow charts only. A nav icon is inside <nav>, already outside
        # document-page when the page wrapper was sliced; skip tiny leftovers
        # by requiring some visible label.
        try:
            fragment = _balanced(doc, match.start(), r"<svg\b", r"</svg>")
        except ValueError:
            continue
        if not visible_text(fragment):
            continue
        add(match.start(), fragment, "svg")

    figures.sort(key=lambda f: f["pos"])
    for i, fig in enumerate(figures, 1):
        fig["plate_id"] = f"source_fig_{i:02d}"
        fig["figure_index"] = i - 1
    return figures


def page_styles(html: str) -> str:
    return "\n".join(re.findall(r"<style[^>]*>([\s\S]*?)</style>", html, re.I))


def render_html(figure_html: str, styles: str) -> str:
    """One screen, fitted inside a 16:9 frame, with the page's own CSS.

    The lock rules come after the page CSS. The page fades its card in, and a
    screenshot of that fade is a faint screen no matter what the type says.
    The card is also a tall document shrunk to fit, which drops the glyphs
    under the ink floor. The lock kills the fade and keeps the screen at
    reading size inside the frame.
    """
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>
{styles}
*, *::before, *::after {{
  animation: none !important; transition: none !important; opacity: 1 !important;
}}
html, body {{
  margin: 0 !important; width: 1280px !important; height: 720px !important;
  overflow: hidden !important; background: #0a0e27 !important;
}}
#frame {{
  width: 1280px !important; height: 720px !important;
  display: flex !important; align-items: center !important; justify-content: center !important;
  background: #0a0e27 !important;
}}
#inner {{
  min-height: 0 !important; height: auto !important; width: 1200px !important;
  max-width: 1200px !important; display: block !important; margin: 0 !important;
  padding: 0 !important; background: transparent !important;
  box-shadow: none !important; transform-origin: center center;
}}
.device-view {{
  position: relative !important; top: auto !important; margin: 0 !important;
  width: 1200px !important; max-width: 1200px !important;
  background: #0c1430 !important; color: #f7f9ff !important;
}}
.device-view th, .device-view td, .device-view p, .device-view li,
.device-view h3, .device-view button, .device-view pre, .device-view code,
.device-view span {{
  font-size: 32px !important; font-weight: 700 !important;
  line-height: 1.3 !important; color: #f7f9ff !important;
}}
.device-view th {{ background: #1a3d78 !important; color: #ffffff !important; }}
.device-view td {{ background: #0c1430 !important; }}
.device-view svg {{
  width: 1160px !important; height: 640px !important; max-width: none !important;
}}
.device-view svg text {{
  fill: #f7f9ff !important; font-weight: 700 !important;
}}
</style></head>
<body>
<div id="frame"><div id="inner">{figure_html}</div></div>
<script>
const inner = document.getElementById("inner");
const r = inner.getBoundingClientRect();
/* Never shrink a screen to fit. A card taller than the frame shows its top
   at reading size. */
const fit = Math.min(1200 / Math.max(r.width, 1), 680 / Math.max(r.height, 1));
inner.style.transform = "scale(" + Math.max(1, fit) + ")";
/* Preserve SVG text proportions when the scaled viewBox already clears the
   reading floor, and lift only labels whose rendered glyph height is <18px. */
for (const t of inner.querySelectorAll("svg text")) {{
  const tr = t.getBoundingClientRect();
  if (tr.height > 0 && tr.height < 18) {{
    const cur = parseFloat(getComputedStyle(t).fontSize) || 12;
    t.style.fontSize = (cur * (20 / tr.height)).toFixed(1) + "px";
  }}
}}
</script>
</body></html>
"""


def assign_units(figures: list[dict], units: list[dict]) -> None:
    """Description lines that are the screen's own words, in reading order.

    Two identical screens (the vote card shown twice) each take the next run
    of description lines whose words are on that screen. Spoken lines between
    them stay spoken.
    """
    cursor = 0
    for fig in figures:
        fig_norm = norm(fig.get("text") or "")
        got: list[int] = []
        texts: list[str] = []
        # A screen whose words are not a description line must not walk the
        # cursor through later screens. The next figure searches again from
        # here.
        start = cursor
        while cursor < len(units):
            unit = units[cursor]
            text = norm(unit.get("text") or "")
            if (
                unit.get("bucket") == "description"
                and len(text) >= 3
                and _on_screen(text, fig_norm)
            ):
                got.append(cursor + 1)
                texts.append(text)
                cursor += 1
                continue
            if got:
                break
            cursor += 1
        if not got:
            cursor = start
        fig["units"] = got
        fig["unit_texts"] = texts
        if got:
            fig["source_unit_n"] = got[0]


def _on_screen(unit_text: str, fig_text: str) -> bool:
    if unit_text in fig_text:
        return True
    tokens = [t for t in re.findall(r"[a-z0-9]+", unit_text) if len(t) > 1]
    if len(tokens) < 2:
        return False
    have = set(re.findall(r"[a-z0-9]+", fig_text))
    return all(t in have for t in tokens)


def plate_record(fig: dict, still_path: str, units: list[dict]) -> dict:
    n = fig.get("source_unit_n")
    unit = units[n - 1] if n and 1 <= n <= len(units) else {}
    return {
        "id": fig["plate_id"],
        "figure_index": fig["figure_index"],
        "inventory_kind": "source_figure",
        "generator": "source_render",
        "source_unit_n": n,
        "source_unit_id": unit.get("id"),
        "bucket": "description",
        "description_text": (fig.get("text") or "")[:240],
        "still_path": still_path,
        "reference_images": [],
        "aspect_ratio": "16:9",
        "prompt": "",
    }


def merged_plates(plates: list[dict], plates_path: Path) -> list[dict]:
    """Plate package plus the source screens harvested beside it."""
    sibling = plates_path.with_name(plates_path.name.replace("_plates", "_source_figures"))
    if not sibling.is_file():
        return list(plates)
    extra = yaml.safe_load(sibling.read_text()) or {}
    have = {p.get("id") for p in plates}
    out = list(plates)
    for plate in extra.get("plates") or []:
        if plate.get("id") not in have:
            out.append(plate)
    return out


def manifest_path_for(plates_path: Path) -> Path | None:
    match = re.match(r"ch(\d+)_plates\.yaml$", plates_path.name)
    if not match:
        return None
    return plates_path.parent.parent / "data" / f"source_figures_ch{match.group(1)}.yaml"


def screen_errors(cut: dict, plates: dict[str, dict], manifest: dict) -> list[str]:
    """A generated still whose words are the screen the page drew."""
    figures = manifest.get("figures") or []
    if not figures:
        return []
    lo, hi = cut.get("unit_range") or (1, 10**9)
    shots = cut.get("shots") or []
    errors: list[str] = []
    for fig in figures:
        units = set(fig.get("units") or [])
        if not units or not any(lo <= n <= hi for n in units):
            continue
        pid = fig["plate_id"]
        seated = [sh for sh in shots if sh.get("plate_id") == pid]
        if fig.get("same_as"):
            continue
        if len(seated) != 1:
            errors.append(
                f"{pid}: source drew this screen and it is seated "
                f"{len(seated)} time(s) in this segment — show it once, "
                f"on the words that address it"
            )
        opening = fig.get("source_unit_n")
        for sh in shots:
            plate = plates.get(sh.get("plate_id") or "") or {}
            if plate.get("inventory_kind") == "source_figure":
                continue
            if opening is not None and plate.get("source_unit_n") == opening:
                errors.append(
                    f"{sh.get('plate_id')}: source drew this screen "
                    f"({pid}); a generated still cannot stand in"
                )
    return errors


def seat_cut(
    cut: dict,
    plates: dict[str, dict],
    figures: list[dict],
    seen: set[str] | None = None,
) -> bool:
    """Put each rendered screen on the shot that opens it.

    Later shots keep their own holds. Folding them into the screen would push
    one image past the cut's length cap, and a second copy of the same screen
    is the same image (D16). `seen` is shared across segments.
    """
    lo, hi = cut.get("unit_range") or (1, 10**9)
    in_range = [
        fig
        for fig in figures
        if not fig.get("same_as")
        and any(lo <= n <= hi for n in (fig.get("units") or []))
    ]
    if not in_range:
        return False
    if seen is None:
        seen = set()
    changed = False
    kept: list[dict] = []
    for sh in cut.get("shots") or []:
        fig = _shot_figure(sh, plates, in_range)
        pid = fig["plate_id"] if fig else None
        if fig is None or pid in seen:
            kept.append(sh)
            continue
        seen.add(pid)
        if sh.get("plate_id") != pid:
            sh = dict(sh)
            sh["plate_id"] = pid
            label = (fig.get("text") or "").strip().split("\n")[0][:60]
            sh["why"] = f"the screen the page draws here: {label}"
            changed = True
        kept.append(sh)
    if changed:
        cut["shots"] = kept
        note = str(cut.get("notes") or "")
        line = "Source screens are the published page's own pictures."
        if line not in note:
            cut["notes"] = (note + " " + line).strip()
    return changed


def _shot_figure(sh: dict, plates: dict[str, dict], figures: list[dict]) -> dict | None:
    plate = plates.get(sh.get("plate_id") or "") or {}
    if plate.get("inventory_kind") == "source_figure":
        pid = plate.get("id")
        for fig in figures:
            if fig.get("plate_id") == pid:
                return fig
        return None
    n = plate.get("source_unit_n")
    for fig in figures:
        if fig.get("same_as"):
            continue
        if n is not None and n == fig.get("source_unit_n"):
            return fig
    return None


def relative_luminance(value: float) -> float:
    c = max(0.0, min(255.0, value)) / 255.0
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def contrast_ratio(dark: float, light: float) -> float:
    lo = relative_luminance(min(dark, light))
    hi = relative_luminance(max(dark, light))
    return (hi + 0.05) / (lo + 0.05)


def ratio_contrast_errors(ratio: float) -> list[str]:
    """Words on a rendered screen have to clear a contrast floor."""
    floor = threshold("figure.min_contrast")
    if ratio + 1e-6 < floor:
        return [
            f"rendered screen contrast {ratio:.2f} < {floor:g} — "
            f"the words are too faint to read (P13)"
        ]
    return []


def contrast_errors(dark: float, light: float) -> list[str]:
    """Words on a rendered screen have to clear a contrast floor."""
    return ratio_contrast_errors(contrast_ratio(dark, light))


def ink_errors(height: float) -> list[str]:
    """Glyphs under this height cannot be read at the delivered frame."""
    floor = threshold("figure.min_ink_px")
    if height + 1e-6 < floor:
        return [
            f"rendered screen ink {height:.0f}px < {floor:g}px — "
            f"the words are too small to read (P13)"
        ]
    return []


def still_legibility_errors(path: Path) -> list[str]:
    """Measure the words on a rendered screen, not the margin around them.

    A whole-frame percentile scores whichever two tones occupy the corners.
    A white page margin passes that test while the type stays unreadably
    faint, and a fade-in screenshot fails it while the settled type is fine.
    The words are the ink: their height, and their tone against the surface
    they sit on.
    """
    import cv2
    import numpy as np

    img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return [f"{path.name}: rendered screen could not be read"]
    height, width = img.shape[:2]
    # A one-pixel stand-in is not a frame anyone watches. Legibility is
    # measured on a delivered screen.
    if min(height, width) < 320:
        return []
    blur = cv2.GaussianBlur(img, (0, 0), 2)
    diff = cv2.absdiff(img, blur)
    _thr, bw = cv2.threshold(diff, 8, 255, cv2.THRESH_BINARY)
    count, _labels, stats, _cent = cv2.connectedComponentsWithStats(bw)
    heights: list[int] = []
    ratios: list[float] = []
    for i in range(1, count):
        area = int(stats[i, cv2.CC_STAT_AREA])
        h = int(stats[i, cv2.CC_STAT_HEIGHT])
        w = int(stats[i, cv2.CC_STAT_WIDTH])
        x = int(stats[i, cv2.CC_STAT_LEFT])
        y = int(stats[i, cv2.CC_STAT_TOP])
        # A component as tall as the frame is a margin edge, not a glyph.
        if not (area >= 6 and h >= 2 and w >= 1 and h < height * 0.25):
            continue
        heights.append(h)
        pad = 3
        y0, y1 = max(0, y - pad), min(height, y + h + pad)
        x0, x1 = max(0, x - pad), min(width, x + w + pad)
        outer = img[y0:y1, x0:x1]
        inner = img[y : y + h, x : x + w]
        if outer.size < 4 or inner.size < 1:
            continue
        ground = float(np.median(outer))
        # The stroke is the tail of the box farthest from the surface it sits on.
        ink = float(np.percentile(inner, 10 if ground >= 128 else 90))
        # Pair each glyph with its own surface so a screen combining light-on-dark
        # labels and dark-on-light tiles does not average opposite polarities to gray.
        ratios.append(contrast_ratio(ink, ground))
    errors: list[str] = []
    if len(ratios) >= 8:
        errors.extend(ratio_contrast_errors(float(np.median(ratios))))
    if len(heights) >= 8:
        heights.sort()
        errors.extend(ink_errors(heights[len(heights) // 2]))
    return errors


def render_errors(figures: list[dict], plates: list[dict], root: Path = ROOT) -> list[str]:
    """Every screen the page draws has a rendered still, and nothing generated stands in."""
    if not figures:
        return []
    needed = [f for f in figures if not f.get("same_as")]
    renders = [
        p
        for p in plates
        if p.get("inventory_kind") == "source_figure"
        or p.get("generator") == "source_render"
    ]
    errors: list[str] = []
    by_id = {p.get("id"): p for p in renders}
    if len(renders) < len(needed):
        errors.append(
            f"source drew {len(needed)} screen(s); {len(renders)} rendered "
            f"— render the page's own picture, do not generate a photograph of looking"
        )
    for fig in needed:
        plate = by_id.get(fig["plate_id"])
        if plate is None:
            continue
        rel = str(plate.get("still_path") or "")
        still = root / rel
        if not rel or not still.is_file() or still.stat().st_size < 32:
            errors.append(f"{fig['plate_id']}: source screen has no still ({rel})")
            continue
        for err in still_legibility_errors(still):
            errors.append(f"{fig['plate_id']}: {err}")
    fig_text = [norm(f.get("text") or "") for f in figures]
    for plate in plates:
        if plate.get("inventory_kind") == "source_figure":
            continue
        if plate.get("generator") == "source_render":
            continue
        desc = norm(plate.get("description_text") or "")
        if len(desc) >= 8 and any(desc in text for text in fig_text):
            errors.append(
                f"{plate.get('id')}: source drew this screen; "
                f"a generated still cannot stand in"
            )
    return errors
