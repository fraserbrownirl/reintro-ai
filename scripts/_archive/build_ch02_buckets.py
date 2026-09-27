#!/usr/bin/env python3
"""Compatibility shim — use scripts/build_buckets.py --chapter 2."""

from __future__ import annotations

import sys

from build_buckets import build_chapter


def main() -> int:
    build_chapter(2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
