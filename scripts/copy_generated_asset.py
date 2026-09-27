#!/usr/bin/env python3
"""Copy a Cursor GenerateImage asset into the project tree.

Usage:
  python3 scripts/copy_generated_asset.py /path/to/asset.png refs/manfred/master_portrait.png
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("dest_rel", type=Path, help="Path relative to repo root")
    args = ap.parse_args()
    dest = args.dest_rel if args.dest_rel.is_absolute() else ROOT / args.dest_rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(args.src, dest)
    print(f"copied {args.src} -> {dest}")


if __name__ == "__main__":
    main()
