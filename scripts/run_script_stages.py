#!/usr/bin/env python3
"""Run every consecutive script stage, then stop where judgment starts.

chapter_status names one next stage and exits. This is the part that takes
the next script stage, runs it, runs its gate, and asks again. It stops when
the next stage is judgment (the session does that, then calls this again),
when the rail is clear, or when the chapter text is not on disk. It does not
classify, cut, or audit, and it does not ask.

  python3 scripts/run_script_stages.py 4
  python3 scripts/run_script_stages.py --work snowmoon1 1
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import yaml

import chapter_status
from workroot import ACCELERANDO, add_work_argument


def gauge(chapter: int, work: str, rail: Path | None) -> dict:
    path = rail or chapter_status.RAIL
    doc = yaml.safe_load(path.read_text())
    ch = chapter_status.Chapter(chapter, work)
    return chapter_status.status_payload(ch, chapter_status.evaluate(ch, doc))


def execute(command: str) -> int:
    steps = []
    for line in command.splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            steps.append(line)
    if not steps:
        return 0
    proc = subprocess.run(
        " && ".join(steps),
        shell=True,
        cwd=chapter_status.ROOT,
    )
    return proc.returncode


def run(chapter: int, work: str = ACCELERANDO, rail: Path | None = None) -> int:
    tried: str | None = None
    while True:
        status = gauge(chapter, work, rail)
        if status["blocked"]:
            print(f"blocked: {status['blocked']}")
            return 0
        nxt = status["next"]
        if not nxt:
            print("done")
            return 0
        if status["next_actor"] != "script":
            print(f"next: {nxt}")
            return 0
        if nxt == tried:
            print(f"FAIL {nxt}: still next after the command and the gate")
            return 1
        tried = nxt
        code = execute(status["next_command"] or "")
        if code != 0:
            print(f"FAIL {nxt} command")
            return code
        if status["next_gate"]:
            code = execute(status["next_gate"])
            if code != 0:
                print(f"FAIL {nxt} gate")
                return code


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    add_work_argument(ap)
    ap.add_argument("chapter", type=int)
    ap.add_argument(
        "--rail",
        type=Path,
        default=None,
        help="rail file (default config/rail.yaml); tests pass a fixture",
    )
    args = ap.parse_args()
    return run(args.chapter, args.work, args.rail)


if __name__ == "__main__":
    raise SystemExit(main())
