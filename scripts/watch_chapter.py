#!/usr/bin/env python3
"""Lay a chapter out in the order it plays.

Three watches, because they answer different questions:

- Place sheets. The scene's first still on the left, the shots that follow it
  on the right. A right-hand image that is a different place is class 26.
- Pair sheets, under ``pairs/``. One image per cut, in play order: the source
  still that just played on the left, the still that plays now on the right.
- Movie frames, under ``frames/``, when the master names an ``out`` mp4.
  One frame at each cut and another every few seconds through the hold.
  That is the continuity pass (class 24). The auditor opens every one of them.

  python3 scripts/watch_chapter.py --master movie/ch02_master.yaml
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

import yaml
from PIL import Image, ImageDraw, ImageFont

from source_figures import merged_plates
from stills_queue import _scene_root
from thresholds import threshold

ROOT = Path(__file__).resolve().parents[1]
THUMB_H = 220
ANCHOR_H = 680
PAIR_H = 420
COLS = 4
PER_PAGE = 8
GAP = 12
LABEL_H = 36


def _abs(path: str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else ROOT / p


def _clock(seconds: float) -> str:
    s = int(round(seconds))
    return f"{s // 60}:{s % 60:02d}"


def _fit(im: Image.Image, height: int) -> Image.Image:
    im = im.convert("RGB")
    w = max(1, int(im.width * height / im.height))
    return im.resize((w, height), Image.Resampling.LANCZOS)


def _timeline_beside(cut_path: Path) -> Path | None:
    name = cut_path.name.replace("_cut", "_timeline", 1)
    if name == cut_path.name:
        return None
    cand = cut_path.with_name(name)
    return cand if cand.is_file() else None


def _scene_for_unit(n: int, locks: list[dict]) -> str:
    for scene in locks:
        units = scene.get("units") or []
        if len(units) == 2 and int(units[0]) <= n <= int(units[1]):
            return str(scene.get("id") or "")
    return ""


def _locks_for(plates_path: Path) -> list[dict]:
    cand = plates_path.with_name(
        plates_path.name.replace("_plates.yaml", "_scene_locks.yaml")
    )
    if not cand.is_file():
        return []
    doc = yaml.safe_load(cand.read_text()) or {}
    return list(doc.get("scenes") or [])


def _append(shots, plates, pid, t, phrase_fallback, hold=0.0):
    plate = plates.get(pid) or {}
    shots.append(
        {
            "t": t,
            "hold": float(hold or 0),
            "plate_id": pid,
            "scene": str(plate.get("scene") or ""),
            "phrase": str(plate.get("stages_phrase") or phrase_fallback or ""),
            "still": plate.get("still_path"),
        }
    )


def frame_schedule(shots: list[dict], interval: float) -> list[dict]:
    """A frame at each cut, then one every `interval` seconds through the hold.

    The next shot's start belongs to that shot. The last shot uses its hold.
    """
    if interval <= 0:
        raise ValueError("frame interval must be positive")
    frames: list[dict] = []
    for i, sh in enumerate(shots):
        start = float(sh["t"])
        if i + 1 < len(shots):
            end = float(shots[i + 1]["t"])
        else:
            end = start + float(sh.get("hold") or 0)
        t = start
        while True:
            frames.append(
                {
                    "id": f"f{len(frames) + 1:04d}",
                    "t": round(t, 3),
                    "plate_id": sh["plate_id"],
                }
            )
            nxt = t + interval
            if nxt >= end - 1e-3:
                break
            t = nxt
    return frames


def _movie_for(master_path: Path) -> Path | None:
    doc = yaml.safe_load(master_path.read_text()) or {}
    out = doc.get("out")
    if not out:
        return None
    path = _abs(str(out))
    return path if path.is_file() else None


def extract_frames(movie: Path, frames: list[dict], dest: Path) -> list[dict]:
    """Write one png per scheduled frame. Existing files are kept."""
    dest.mkdir(parents=True, exist_ok=True)
    rows = []
    for fr in frames:
        png = dest / f"{fr['id']}.png"
        if not png.is_file() or png.stat().st_size == 0:
            proc = subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-ss",
                    f"{fr['t']:.3f}",
                    "-i",
                    str(movie),
                    "-frames:v",
                    "1",
                    str(png),
                ],
                capture_output=True,
            )
            if proc.returncode != 0 or not png.is_file():
                err = proc.stderr.decode(errors="replace")[-400:]
                raise RuntimeError(
                    f"ffmpeg could not extract {fr['id']} at {fr['t']}: {err}"
                )
        row = dict(fr)
        row["path"] = (
            str(png.relative_to(ROOT)) if png.is_relative_to(ROOT) else str(png)
        )
        rows.append(row)
    return rows


def _load_shots(master_path: Path) -> tuple[list[dict], dict[str, dict]]:
    master = yaml.safe_load(master_path.read_text())
    shots: list[dict] = []
    plates: dict[str, dict] = {}
    origin = 0.0
    for seg in master.get("segments") or []:
        cut_path = _abs(seg["cut"])
        cut = yaml.safe_load(cut_path.read_text())
        if cut.get("plates") and not plates:
            plates_path = _abs(cut["plates"])
            pkg = yaml.safe_load(plates_path.read_text())
            locks = _locks_for(plates_path)
            plates = {}
            for plate in merged_plates(pkg.get("plates") or [], plates_path):
                if not plate.get("scene") and plate.get("source_unit_n") is not None:
                    plate = dict(plate)
                    plate["scene"] = _scene_for_unit(int(plate["source_unit_n"]), locks)
                plates[plate["id"]] = plate
        timeline = _timeline_beside(cut_path)
        if timeline is not None:
            doc = yaml.safe_load(timeline.read_text())
            for sh in doc.get("shots") or []:
                pid = sh.get("plate_id")
                if pid:
                    _append(
                    shots,
                    plates,
                    pid,
                    origin + float(sh.get("start") or 0),
                    sh.get("why"),
                    sh.get("hold_seconds") or sh.get("duration") or 0,
                )
            origin += float(doc.get("total_seconds") or 0)
            continue
        local = 0.0
        for sh in cut.get("shots") or []:
            pid = sh.get("plate_id")
            if not pid:
                continue
            off = float(sh.get("at_offset_seconds") or 0)
            hold = float(sh.get("hold_seconds") or 0)
            start = off if off > local else local
            _append(shots, plates, pid, origin + start, sh.get("why"), hold)
            local = max(local, start + hold)
        origin += local
    shots.sort(key=lambda s: (s["t"], s["plate_id"]))
    return shots, plates


def consecutive_pairs(shots: list[dict]) -> list[dict]:
    """Every cut, in the order the movie plays it.

    The pair is the previous shot and the shot that replaces it. A scene
    boundary is still a cut: the words on that cut are what may change the
    place, and the two frames are how you see whether they did.
    """
    pairs = []
    for n, (prev, curr) in enumerate(zip(shots, shots[1:]), start=1):
        pairs.append(
            {
                "n": n,
                "prev_t": prev["t"],
                "t": curr["t"],
                "prev": prev["plate_id"],
                "curr": curr["plate_id"],
                "prev_scene": prev.get("scene") or "",
                "curr_scene": curr.get("scene") or "",
                "prev_phrase": prev.get("phrase") or "",
                "curr_phrase": curr.get("phrase") or "",
                "prev_still": prev.get("still"),
                "curr_still": curr.get("still"),
            }
        )
    return pairs


def _frame(cell_still, height: int) -> Image.Image:
    path = _abs(cell_still) if cell_still else None
    if path is not None and path.is_file():
        return _fit(Image.open(path), height)
    blank = Image.new("RGB", (height * 16 // 9, height), (40, 40, 40))
    draw = ImageDraw.Draw(blank)
    draw.text((12, height // 2), "no still", fill=(220, 80, 80), font=ImageFont.load_default())
    return blank


def _pair_page(pair: dict, dest: Path) -> None:
    left = _frame(pair.get("prev_still"), PAIR_H)
    right = _frame(pair.get("curr_still"), PAIR_H)
    width = GAP + left.width + GAP + right.width + GAP
    height = GAP + PAIR_H + LABEL_H + GAP
    sheet = Image.new("RGB", (width, height), (16, 16, 16))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()
    sheet.paste(left, (GAP, GAP))
    sheet.paste(right, (GAP + left.width + GAP, GAP))
    draw.text(
        (GAP, GAP + left.height + 4),
        f"{_clock(pair['prev_t'])}  {pair['prev']}",
        fill=(220, 220, 220),
        font=font,
    )
    draw.text(
        (GAP + left.width + GAP, GAP + right.height + 4),
        f"{_clock(pair['t'])}  {pair['curr']}",
        fill=(220, 220, 220),
        font=font,
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dest)


def _page(
    anchor: Image.Image,
    root_id: str,
    cells: list[dict],
    dest: Path,
) -> None:
    thumbs = []
    for cell in cells:
        path = _abs(cell["still"]) if cell.get("still") else None
        if path is not None and path.is_file():
            thumb = _fit(Image.open(path), THUMB_H)
        else:
            thumb = Image.new("RGB", (THUMB_H * 16 // 9, THUMB_H), (40, 40, 40))
        thumbs.append(thumb)
    grid_w = COLS * (max(t.width for t in thumbs) + GAP)
    rows = (len(thumbs) + COLS - 1) // COLS
    grid_h = rows * (THUMB_H + LABEL_H + GAP)
    anchor_im = _fit(anchor, min(ANCHOR_H, max(grid_h, THUMB_H)))
    width = GAP + anchor_im.width + GAP + grid_w + GAP
    height = GAP + max(anchor_im.height + LABEL_H, grid_h) + GAP
    sheet = Image.new("RGB", (width, height), (16, 16, 16))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()
    sheet.paste(anchor_im, (GAP, GAP))
    draw.text((GAP, GAP + anchor_im.height + 4), f"place  {root_id}", fill=(220, 220, 220), font=font)
    col_w = max(t.width for t in thumbs) + GAP
    for i, (cell, thumb) in enumerate(zip(cells, thumbs)):
        c, r = i % COLS, i // COLS
        x = GAP + anchor_im.width + GAP + c * col_w
        y = GAP + r * (THUMB_H + LABEL_H + GAP)
        sheet.paste(thumb, (x, y))
        draw.text(
            (x, y + thumb.height + 4),
            f"{_clock(cell['t'])}  {cell['plate_id']}",
            fill=(220, 220, 220),
            font=font,
        )
    dest.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dest)


def build(master_path: Path, out_dir: Path | None = None) -> list[Path]:
    shots, plates = _load_shots(master_path)
    if out_dir is None:
        stills = next(
            (_abs(p["still_path"]).parent for p in plates.values() if p.get("still_path")),
            master_path.parent / "watch",
        )
        out_dir = stills.parent / "watch" if stills.name == "stills" else stills / "watch"
    by_scene: dict[str, list[dict]] = {}
    for sh in shots:
        by_scene.setdefault(sh["scene"] or "_", []).append(sh)
    written: list[Path] = []
    manifest: list[dict] = []
    pair_dir = out_dir / "pairs"
    pair_rows: list[dict] = []
    for pair in consecutive_pairs(shots):
        dest = pair_dir / f"{pair['n']:04d}.png"
        _pair_page(pair, dest)
        written.append(dest)
        image = str(dest.relative_to(ROOT)) if dest.is_relative_to(ROOT) else str(dest)
        pair_rows.append(
            {
                "n": pair["n"],
                "t": _clock(pair["t"]),
                "prev_t": _clock(pair["prev_t"]),
                "prev": pair["prev"],
                "curr": pair["curr"],
                "prev_scene": pair["prev_scene"],
                "curr_scene": pair["curr_scene"],
                "prev_phrase": pair["prev_phrase"],
                "curr_phrase": pair["curr_phrase"],
                "image": image,
            }
        )
    for scene, group in by_scene.items():
        root = _scene_root(list(plates.values()), scene) if scene != "_" else None
        root_still = _abs(root["still_path"]) if root and root.get("still_path") else None
        if root is None or root_still is None or not root_still.is_file():
            # A cut shot with no scene lock — a published screen, a plate the
            # locks do not name — is still on screen. The sheet uses that
            # shot's own still on the left rather than dropping it.
            usable = [
                sh for sh in group if sh.get("still") and _abs(sh["still"]).is_file()
            ]
            if not usable:
                manifest.append({"scene": scene, "skipped": "no place still"})
                continue
            anchor = Image.open(_abs(usable[0]["still"]))
            root = {"id": usable[0]["plate_id"]}
            later = usable[1:] or usable
        else:
            anchor = Image.open(root_still)
            later = [sh for sh in group if sh["plate_id"] != root["id"]]
        if not later:
            continue
        pages = [later[i : i + PER_PAGE] for i in range(0, len(later), PER_PAGE)]
        for n, page in enumerate(pages, start=1):
            dest = out_dir / f"{scene}_{n:02d}.png"
            _page(anchor, root["id"], page, dest)
            written.append(dest)
            manifest.append(
                {
                    "scene": scene,
                    "place": root["id"],
                    "sheet": str(dest.relative_to(ROOT)) if dest.is_relative_to(ROOT) else str(dest),
                    "shots": [
                        {"t": _clock(c["t"]), "plate_id": c["plate_id"], "phrase": c["phrase"]}
                        for c in page
                    ],
                }
            )
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "manifest.yaml").write_text(
        yaml.safe_dump({"pairs": pair_rows, "sheets": manifest}, sort_keys=False)
    )
    movie = _movie_for(master_path)
    if movie is not None and shots:
        interval = float(threshold("continuity.frame_interval_seconds"))
        scheduled = frame_schedule(shots, interval)
        rows = extract_frames(movie, scheduled, out_dir / "frames")
        (out_dir / "frames" / "manifest.yaml").write_text(
            yaml.safe_dump(
                {
                    "interval_seconds": interval,
                    "movie": str(movie),
                    "frames": rows,
                },
                sort_keys=False,
            )
        )
    return written


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--master", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    written = build(args.master, args.out)
    pairs = [p for p in written if p.parent.name == "pairs"]
    print(f"PASS watch sheets ({len(written) - len(pairs)} place, {len(pairs)} pairs)")


if __name__ == "__main__":
    main()
