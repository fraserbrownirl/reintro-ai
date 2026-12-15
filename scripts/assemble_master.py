#!/usr/bin/env python3
"""Stitch versioned segment animatics into out/video/ch01_master.mp4.

Usage:
  python3 scripts/assemble_master.py
  python3 scripts/assemble_master.py --master movie/ch01_master.yaml
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    ap = argparse.ArgumentParser()
    # No default chapter: a bare run used to assemble ch01 whatever you meant,
    # and the tip it overwrote was the one nobody was looking at.
    ap.add_argument("--master", type=Path, required=True)
    args = ap.parse_args()
    path = args.master if args.master.is_absolute() else ROOT / args.master
    doc = yaml.safe_load(path.read_text())
    segs = doc.get("segments") or []
    if not segs:
        raise SystemExit("master YAML has no segments")

    parts: list[Path] = []
    for i, seg in enumerate(segs):
        rel = seg["animatic"]
        p = ROOT / rel
        if not p.is_file():
            raise SystemExit(f"segment {i} ({seg.get('id')}): missing {rel}")
        parts.append(p)
        print(f"  + {rel}  ({seg.get('unit_range')})")

    out = ROOT / doc["out"]
    out.parent.mkdir(parents=True, exist_ok=True)
    version_out = doc.get("version_out")
    version_path = ROOT / version_out if version_out else None

    # filter_complex concat (full decode/re-encode). The concat demuxer can emit
    # corrupt H.264 across segment boundaries even when re-encoding — class
    # failure on the fresh ch01 stitch (2026-08-02).
    n = len(parts)
    inputs: list[str] = []
    for p in parts:
        inputs += ["-i", str(p)]
    labels = "".join(f"[{i}:v:0][{i}:a:0]" for i in range(n))
    fc = f"{labels}concat=n={n}:v=1:a=1[v][a]"
    cmd = [
        "ffmpeg", "-y", *inputs,
        "-filter_complex", fc,
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "1",
        "-movflags", "+faststart",
        str(out),
    ]
    print(f"stitch → {out.relative_to(ROOT)}  (filter concat n={n})")
    subprocess.run(cmd, check=True, cwd=ROOT)

    if version_path:
        version_path.write_bytes(out.read_bytes())
        print(f"version → {version_path.relative_to(ROOT)}")

    dur = subprocess.check_output(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(out),
        ],
        text=True,
    ).strip()
    # The pin is both the input and a produced artifact. Leaving its mtime
    # behind the cuts makes a finished stitch look stale, and the runner
    # stitches again.
    path.touch()
    print(f"master OK  duration={float(dur):.2f}s  segments={len(parts)}")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        sys.exit(e.returncode)
