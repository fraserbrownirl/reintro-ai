#!/usr/bin/env python3
"""24/7 build supervisor — the heartbeat that keeps a chapter build moving.

The stall this exists to kill: image generation only happens inside agent
turns, so when the driving session went quiet (ended, summarized, machine
slept) the build sat at zero throughput until an operator noticed — 12-hour
overnight gaps on ch05. This process is the part that never sleeps: it
watches the stills queue and prints one wake sentinel per tick, telling the
armed agent session exactly what the build needs *now*. It performs no
judgment and generates nothing — it is a clock with a status report attached.

Run it under caffeinate so the machine stays awake with it:

  caffeinate -dims python3 scripts/build_supervisor.py --chapter 5

An agent session arms a monitor on this terminal's output matching
^AGENT_BUILD_WAKE_ch05 and acts on each wake's `prompt`. If the session dies,
any fresh session re-arms on the same running terminal — no state is lost,
because the queue state is the repo itself (scripts/stills_queue.py).

Emission policy: sample often, speak rarely. Cursor terminates watchers whose
patterns match too noisily, which is how the 2026-08-10 foreman went deaf —
a wake every tick killed its monitor and the build sat silent behind a
faithfully-printing supervisor. So a wake is emitted only when the kind
changes (work→stalled etc.) or the heartbeat period has passed; ticks in
between just sample the queue.

Generation cost rule (operator, 2026-08-10): GenerateImage runs ONLY on
Cursor-pool models (cursor-grok-4.5-medium / composer-2.5-fast / Auto), never
on an API-billed model. The foreman chat receiving these wakes must itself
run on a Cursor-pool model — an API-billed foreman pays for every wake.

Worker reality (measured 2026-08-09/10, 20+ workers sampled): worker
subagents die with "Connection failed repeatedly" before their first
GenerateImage almost every time, on every model tried, from every parent
session — while in-session generation banks reliably. So the engine is
inverted: the foreman GRINDS IN-SESSION as the primary generator (allowed
precisely because the foreman is Cursor-pool), and probes the worker channel
with a single subagent only occasionally — scaling workers back up only
after a probe actually banks a still. Claims self-expire, so a dead
worker's plate is re-served automatically.

Wake kinds:
  work        stills owed — grind in-session, keep at most one worker probe out
  stalled     stills owed but no new still in --stall-minutes — stop probing,
              grind in-session only
  stage_done  nothing owed — run the provenance gate and advance the rail
              (chapter_status prints the next command); supervisor exits
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

from workroot import ACCELERANDO, add_work_argument, resolve_work  # noqa: E402


def queue_status(chapter: int, work_id: str = ACCELERANDO) -> dict:
    cmd = [
        sys.executable,
        str(ROOT / "scripts/stills_queue.py"),
        "--chapter",
        str(chapter),
    ]
    if work_id != ACCELERANDO:
        cmd.extend(["--work", work_id])
    cmd.append("status")
    out = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def emit(chapter: int, kind: str, status: dict, prompt: str) -> None:
    payload = {
        "kind": kind,
        "chapter": chapter,
        "owed": status["owed"],
        "delivered": status["delivered"],
        "blocked": status["blocked"],
        "failed": len(status["failed"]),
        "newest_still_age_s": status["newest_still_age_s"],
        "prompt": prompt,
    }
    print(f"AGENT_BUILD_WAKE_ch{chapter:02d} {json.dumps(payload)}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--chapter", type=int, required=True)
    add_work_argument(ap)
    ap.add_argument("--interval", type=int, default=120, help="seconds per sample")
    ap.add_argument(
        "--stall-minutes",
        type=int,
        default=12,
        help="no new still for this long while owed > 0 → stalled wake",
    )
    ap.add_argument(
        "--heartbeat-minutes",
        type=int,
        default=15,
        help="re-emit the current wake at most this often (watcher-noise cap)",
    )
    args = ap.parse_args()
    ch = args.chapter
    work = resolve_work(args.work)
    work_flag = work.flag
    prefix = "" if work.root == ROOT else f"{work.root.relative_to(ROOT).as_posix()}/"

    queue_cmd = f"python3 scripts/stills_queue.py --chapter {ch}{work_flag}"
    last_kind = None
    last_emit = 0.0
    while True:
        status = queue_status(ch, work.id)
        age = status["newest_still_age_s"]
        if status["owed"] == 0 and status["blocked"] == 0:
            kind = "stage_done"
            prompt = (
                f"ch{ch:02d} stills complete ({status['delivered']} delivered, "
                f"{len(status['failed'])} failed marks — `{queue_cmd} retry-failed` "
                f"if any deserve another roll). Run the gate: python3 "
                f"scripts/validate_plate_provenance.py --plates "
                f"{prefix}movie/ch{ch:02d}_plates.yaml, then python3 "
                f"scripts/chapter_status.py{work_flag} {ch} and start the next stage "
                f"unattended. Supervisor has exited; restart it if a later "
                f"stage regenerates stills."
            )
        elif age is not None and age > args.stall_minutes * 60:
            kind = "stalled"
            prompt = (
                f"ch{ch:02d} stills STALLED: {status['owed']} owed and no new "
                f"still in {age // 60} min. Do NOT launch more workers — "
                f"grind in this session NOW (you are on a Cursor-pool model; "
                f"that is why it is allowed): loop `{queue_cmd} next --claim "
                f"main --model <your-slug>` → GenerateImage(prompt verbatim, "
                f"16:9, reference_images) → `{queue_cmd} copy <asset> "
                f"<plate_id>`. DO NOT END YOUR TURN while plates are owed — "
                f"notification delivery to this chat is slow, so an ended "
                f"turn is hours of dead build; keep looping plate after "
                f"plate. Two retries on error then `{queue_cmd} fail "
                f"<plate_id> --model <slug>` and move on. Never generate on "
                f"an API-billed model. Do not ask; act."
            )
        else:
            kind = "work"
            prompt = (
                f"ch{ch:02d} stills: {status['owed']} owed, "
                f"{status['delivered']} delivered. PRIMARY DUTY: grind "
                f"in-session (Cursor-pool model — allowed): loop `{queue_cmd} "
                f"next --claim main --model <your-slug>` → GenerateImage"
                f"(prompt verbatim, 16:9, reference_images) → `{queue_cmd} "
                f"copy <asset> <plate_id>`. DO NOT END YOUR TURN while "
                f"plates are owed — wakes are crash recovery, not cadence; "
                f"an ended turn waits hours for redelivery. Workers are a "
                f"PROBE, not the engine: at most one trial subagent at a "
                f"time (cursor-grok-4.5-medium / composer-2.5-fast, "
                f"~12-plate lease, --model set); scale up only after a probe "
                f"actually banks. Never generate on an API-billed model. No "
                f"questions."
            )

        now = time.time()
        if kind != last_kind or now - last_emit >= args.heartbeat_minutes * 60:
            emit(ch, kind, status, prompt)
            last_kind, last_emit = kind, now
        if kind == "stage_done":
            return
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
