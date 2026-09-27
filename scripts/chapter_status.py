#!/usr/bin/env python3
"""What does a one-shot run of this chapter still owe?

The build entry point. The north star is a script in and a movie out in one
unattended pass, so this reports the *distance to that*, measured from the
artifacts on disk rather than described in a prompt: which stages a run has
actually completed, which are stale because something upstream moved, how many
distinct images the pinned cut owes under D16, and the next command with its
gate. If an agent needs a hand-written brief to run a chapter, the defect is
here or in config/rail.yaml — never in the prompt, because a prompt fixes one
run and the rail fixes every run.

Usage:
  python3 scripts/chapter_status.py 4
  python3 scripts/chapter_status.py 4 --json
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Callable

import yaml

from thresholds import threshold
from workroot import ACCELERANDO, resolve_work

ROOT = Path(__file__).resolve().parents[1]
RAIL = ROOT / "config" / "rail.yaml"

TODO = "todo"
OK = "ok"
STALE = "stale"
SHORT = "short"

MARKS = {OK: "ok    ", TODO: "todo  ", STALE: "check ", SHORT: "SHORT "}

# What blocks the build, in the order the rail cares about. `stale` is advisory:
# it is an mtime observation, which is evidence that something upstream moved,
# not proof the output is wrong.
BLOCKING = (TODO, SHORT)


@lru_cache(maxsize=None)
def read_yaml(path: Path) -> dict:
    try:
        return yaml.safe_load(path.read_text()) or {}
    except (yaml.YAMLError, OSError):
        return {}


class Chapter:
    """Lazily-read, cached view of one chapter's artifacts."""

    def __init__(self, n: int, work_id: str = ACCELERANDO) -> None:
        self.n = n
        self.work = resolve_work(work_id)
        self._cache: dict = {}

    @property
    def nn(self) -> str:
        return f"{self.n:02d}"

    def expand(self, s: str) -> str:
        """Placeholders only. Globs are relative to the work root."""
        return (
            s.replace("{NN}", self.nn)
            .replace("{N}", str(self.n))
            .replace("{WORK}", "")
        )

    def display(self, pattern: str) -> str:
        """Repo-relative path, so a workbook's missing file is not Accelerando's."""
        rel = self.expand(pattern)
        if self.work.root == ROOT:
            return rel
        return f"{self.work.root.relative_to(ROOT).as_posix()}/{rel}"

    def expand_command(self, s: str) -> str:
        """A command the agent runs from the repo root.

        A line that carries `{WORK}` is a stage script: it resolves its own
        paths from `--work`, so those paths must not also be prefixed. A line
        without it (a gate, a path in a comment) is rewritten so `movie/` and
        `data/` point inside the workbook.
        """
        lines = []
        for line in s.splitlines():
            worked = "{WORK}" in line
            line = (
                line.replace("{NN}", self.nn)
                .replace("{N}", str(self.n))
                .replace("{WORK}", self.work.flag)
            )
            if self.work.id != ACCELERANDO and not worked:
                line = re.sub(
                    r"(?<![\w./])(data|movie|out|docs)/",
                    f"works/{self.work.id}/\\1/",
                    line,
                )
            lines.append(line)
        return "\n".join(lines)

    def paths(self, pattern: str) -> "list[Path]":
        key = ("paths", pattern)
        if key not in self._cache:
            self._cache[key] = sorted(self.work.root.glob(self.expand(pattern)))
        return self._cache[key]

    def load(self, pattern: str) -> dict:
        found = self.paths(pattern)
        return read_yaml(found[0]) if found else {}

    @property
    def plates(self) -> "list[dict]":
        return self.load("movie/ch{NN}_plates.yaml").get("plates") or []

    @property
    def buckets(self) -> "list[dict]":
        return self.load("movie/ch{NN}_buckets_v1.yaml").get("units") or []

    @property
    def master(self) -> dict:
        return self.load("movie/ch{NN}_master.yaml")

    @property
    def pinned_cut_paths(self) -> "list[Path]":
        return [
            ROOT / seg["cut"]
            for seg in self.master.get("segments") or []
            if (ROOT / seg["cut"]).is_file()
        ]

    @property
    def pinned_cuts(self) -> "list[dict]":
        return [read_yaml(p) for p in self.pinned_cut_paths]

    @property
    def timelines(self) -> "list[dict]":
        """Only the timelines the master pins.

        Superseded versions stay on disk beside the pinned ones (`_v1` … `_v6`),
        so globbing timelines sums a chapter's running time several times over
        and every figure derived from it is fiction. The master is the only
        statement of which cut ships.
        """
        found = []
        for cut in self.pinned_cut_paths:
            timeline = cut.with_name(
                re.sub(
                    r"_cut(_v\d+)?$",
                    lambda m: f"_timeline{m.group(1) or ''}",
                    cut.stem,
                )
                + ".yaml"
            )
            if timeline.is_file():
                found.append(read_yaml(timeline))
        return found


@dataclass
class Verdict:
    state: str
    detail: str
    note: str = ""


@dataclass
class Stage:
    spec: dict
    verdict: Verdict
    artifacts: "list[Path]" = field(default_factory=list)

    @property
    def id(self) -> str:
        return self.spec["id"]


# ---------------------------------------------------------------- stage checks
# A check adds substance the file listing cannot see. Existence and staleness
# are generic (below); these answer "present but not actually sufficient".

Check = Callable[["Chapter", dict], "Verdict | None"]
CHECKS: "dict[str, Check]" = {}


def check(stage_id: str):
    def wrap(fn: "Check") -> "Check":
        CHECKS[stage_id] = fn
        return fn

    return wrap


@check("classify")
def _classify(ch: Chapter, spec: dict) -> "Verdict | None":
    units = ch.buckets
    sheets = ch.paths("data/classify_batches_ch{NN}/_judge_sheets/batch_*.txt")
    judged = ch.paths("data/classify_batches_ch{NN}/batch_*_out.json")
    if not units:
        if sheets:
            # Report the loop as a count, because an open-ended "judge the
            # chapter" reads like a decision to take and a bounded 3/20 reads
            # like work in progress. The first framing is what makes an agent
            # stop and ask; this stage is where a run gets abandoned.
            return Verdict(
                TODO,
                f"{len(judged)}/{len(sheets)} sheets judged",
                f"write batch_K_out.json per sheet, then fold into "
                f"movie/ch{ch.nn}_buckets_v1.yaml",
            )
        return None
    reasoned = sum(1 for u in units if (u.get("reason") or "").strip())
    detail = f"{len(units)} units judged, {len(sheets)} sheet(s) of provenance"
    if not sheets:
        return Verdict(
            SHORT,
            detail,
            "no judge sheets committed — nothing shows these buckets were judged "
            "rather than generated",
        )
    if reasoned < len(units):
        return Verdict(SHORT, detail, f"{len(units) - reasoned} unit(s) carry no reason")
    return Verdict(OK, detail)


@check("bibles")
def _bibles(ch: Chapter, spec: dict) -> "Verdict | None":
    """Bibles are shared across chapters, so presence proves nothing by itself.

    What matters is whether *this* chapter's speaking cast is covered — the
    ch02 failure was a recurring character shipped with no look harvest while
    the directory looked full because the protagonist had one.
    """
    cast_doc = read_yaml(ch.work.root / "data" / "dialog_cast.yaml").get("by_unit_id") or {}
    cast = {
        name
        for unit_id, name in cast_doc.items()
        if unit_id.startswith(f"ch{ch.nn}_")
    }
    if not cast:
        return Verdict(TODO, "no speaking cast assigned for this chapter yet")
    have = {p.name[: -len("_bible.yaml")] for p in ch.paths("data/characters/*_bible.yaml")}
    missing = sorted(cast - have)
    detail = f"{len(cast - set(missing))}/{len(cast)} of this chapter's cast has a bible"
    if missing:
        return Verdict(
            SHORT,
            detail,
            f"no look harvest for {', '.join(missing)} — judge which of these are "
            f"embodied (a voice-only system needs no face) and harvest the rest",
        )
    return Verdict(OK, detail)


@check("scenery")
def _scenery(ch: Chapter, spec: dict) -> "Verdict | None":
    spoken = sum(1 for u in ch.buckets if u.get("bucket") in ("narration", "dialog"))
    harvested = [p for p in ch.plates if p.get("inventory_kind") == "narration_scenery"]
    judged = ch.paths("data/scenery_batches_ch{NN}/judged.yaml")
    if not judged:
        return Verdict(
            TODO,
            f"0 of {spoken} spoken units judged for scenery",
            "narration is where most of the picture lives; a description-only "
            "harvest starves the cut (P10)",
        )
    if not harvested:
        return Verdict(
            SHORT,
            f"judged sheet present, 0 scenery plates written",
            "run build_plates.py --scenery to turn the judgment into plates",
        )
    return Verdict(OK, f"{len(harvested)} scenery plate(s) from {spoken} spoken units")


@check("plates")
def _plates(ch: Chapter, spec: dict) -> "Verdict | None":
    plates = ch.plates
    if not plates:
        return None
    derived = sum(1 for p in plates if p.get("derivation"))
    anchors = len(plates) - derived
    detail = f"{len(plates)} plates ({anchors} text rolls, {derived} derived)"
    need = _images_needed(ch)
    if need and len(plates) < need:
        return Verdict(
            SHORT,
            detail,
            f"D16 needs ≈{need} distinct images for the pinned running time; "
            f"{need - len(plates)} short",
        )
    if not derived:
        return Verdict(
            SHORT,
            detail,
            "no derivation records — independent text rolls of the same scene "
            "re-invent the room (P2)",
        )
    return Verdict(OK, detail)


@check("stills")
def _stills(ch: Chapter, spec: dict) -> "Verdict | None":
    plates = ch.plates
    if not plates:
        return Verdict(TODO, "no plate records to render yet")
    have = sum(1 for p in plates if (ROOT / p["still_path"]).is_file())
    detail = f"{have}/{len(plates)} delivered"
    if have == 0:
        return Verdict(TODO, detail)
    if have < len(plates):
        return Verdict(SHORT, detail, f"{len(plates) - have} plate(s) unrendered")
    return Verdict(OK, detail)


@check("cut")
def _cut(ch: Chapter, spec: dict) -> "Verdict | None":
    cuts = ch.pinned_cuts
    if not cuts:
        return None
    shots = [s for c in cuts for s in (c.get("shots") or [])]
    images = {s.get("plate_id") for s in shots}
    detail = f"{len(cuts)} segment(s), {len(shots)} shots, {len(images)} distinct images"
    scaffolded = [c for c in cuts if "author_directed_cut" in str(c.get("authored_by"))]
    if len(images) < len(shots):
        return Verdict(
            SHORT,
            detail,
            f"D16: {len(shots) - len(images)} shot(s) reuse an image already on screen",
        )
    if scaffolded:
        return Verdict(
            SHORT,
            detail,
            f"{len(scaffolded)} cut(s) still stamped by the scaffold author — a "
            f"scaffold is not a directed tip cut",
        )
    return Verdict(OK, detail)


@check("master")
def _master(ch: Chapter, spec: dict) -> "Verdict | None":
    sources = {t.get("prompt_source") for t in ch.timelines} - {None}
    if sources and sources <= {"description_only"}:
        mins = sum(float(t.get("total_seconds") or 0) for t in ch.timelines) / 60
        return Verdict(
            SHORT,
            f"assembled, {mins:.0f} min",
            "every pinned timeline reads prompt_source: description_only — this "
            "tip predates the narration-scenery harvest",
        )
    return None


@check("audit")
def _audit(ch: Chapter, spec: dict) -> "Verdict | None":
    traces = ch.paths("docs/audits/ch{NN}_*.md")
    video = ch.paths("out/video/ch{NN}_master.mp4")
    if not traces:
        return Verdict(
            TODO,
            "no audit on record",
            "a tip nobody audited is an incomplete build, not a finished one",
        )
    newest = max(t.stat().st_mtime for t in traces)
    if video and newest < video[0].stat().st_mtime:
        return Verdict(
            STALE,
            f"newest audit {Path(max(traces, key=lambda p: p.stat().st_mtime)).name}",
            "the tip was reassembled after its last audit",
        )
    return Verdict(OK, f"{len(traces)} audit(s) on record")


def _images_needed(ch: Chapter) -> "int | None":
    """Distinct images D16 demands for the pinned running time.

    Derived from what the chapter already pins, so the arithmetic is never a
    number an agent was told: spoken seconds ÷ the hold the band centres on.
    """
    seconds = sum(float(t.get("total_seconds") or 0) for t in ch.timelines)
    if not seconds:
        return None
    hold = (threshold("hold.author_min") + threshold("hold.soft_seconds")) / 2
    return int(seconds / hold)


def one_shot_distance(stages: "list[Stage]") -> str:
    """How far this chapter is from the thing the repo is actually building.

    Not a progress bar: the point of the count is that a finished chapter which
    needed steering is worth less than an unfinished one that exposed the rule
    the steering stood in for.
    """
    owed = [s for s in stages if s.verdict.state in BLOCKING]
    if not owed:
        return "one-shot: this chapter is complete on the rail."
    judged = [s for s in owed if s.spec.get("actor") == "agent"]
    lines = [
        f"one-shot: {len(stages) - len(owed)}/{len(stages)} stages complete · "
        f"{len(owed)} owed ({len(judged)} judgment, {len(owed) - len(judged)} script)",
        "  " + ", ".join(s.id for s in owed),
        "  every one of those is the agent's to run unattended; if any needs the "
        "operator, that gap is a missing rule or gate, not a question to ask",
    ]
    return "\n".join(lines)


def d16_arithmetic(ch: Chapter) -> str:
    """The inventory sum, both sides, so nobody has to be told the number."""
    need = _images_needed(ch)
    if not need:
        return "D16: nothing pinned yet — inventory demand unknown."
    plates = len({p["id"] for p in ch.plates})
    shots = [s for c in ch.pinned_cuts for s in (c.get("shots") or [])]
    used = len({s.get("plate_id") for s in shots})
    seconds = sum(float(t.get("total_seconds") or 0) for t in ch.timelines)
    band = f"{threshold('hold.author_min'):.1f}–{threshold('hold.soft_seconds'):.1f}s"
    out = [
        f"D16 (one image once) · {seconds / 60:.0f} min of VO",
        f"  needs   ≈{need} distinct images to hold inside the {band} band",
        f"  harvest  {plates} plate records",
        f"  pinned   {len(shots)} shots drawing on {used} distinct images",
    ]
    if len(shots) > used:
        out.append(f"  → {len(shots) - used} pinned shot(s) repeat an image (D16 fail)")
    if need > plates:
        out.append(
            f"  → harvest is {need - plates} images short of the band; the gap is "
            f"closed by derivations off scene anchors and judged narration "
            f"scenery, never by holding longer"
        )
    if shots and seconds / len(shots) > threshold("hold.soft_seconds"):
        out.append(
            f"  → pinned average hold {seconds / len(shots):.1f}s is above the band "
            f"top, which is what a thin harvest looks like from the cut side"
        )
    return "\n".join(out)


# ------------------------------------------------------------------ evaluation


def newest(paths: "list[Path]") -> float:
    return max((p.stat().st_mtime for p in paths), default=0.0)


def oldest(paths: "list[Path]") -> float:
    return min((p.stat().st_mtime for p in paths), default=0.0)


def evaluate(ch: Chapter, rail: dict) -> "list[Stage]":
    stages: "list[Stage]" = []
    found: "dict[str, list[Path]]" = {}
    for spec in rail["stages"]:
        artifacts: "list[Path]" = []
        missing: "list[str]" = []
        for pattern in spec.get("produces") or []:
            hits = ch.paths(pattern)
            artifacts.extend(hits)
            if not hits:
                missing.append(ch.display(pattern))
        found[spec["id"]] = artifacts

        verdict = (CHECKS.get(spec["id"]) or (lambda *_: None))(ch, spec)
        if verdict is None:
            if missing:
                verdict = Verdict(TODO, f"missing {', '.join(missing)}")
            else:
                names = [str(p.relative_to(ROOT)) for p in artifacts[:2]]
                extra = f" +{len(artifacts) - 2} more" if len(artifacts) > 2 else ""
                verdict = Verdict(OK, ", ".join(names) + extra)

        # Staleness is upstream truth, not a per-stage opinion: if a dependency
        # moved after this stage's output was written, the output is a claim
        # about a version that no longer exists.
        if verdict.state == OK and artifacts:
            behind = [
                dep
                for dep in spec.get("depends_on") or []
                if newest(found.get(dep) or []) > oldest(artifacts)
            ]
            if behind:
                verdict = Verdict(
                    STALE,
                    verdict.detail,
                    f"written before {', '.join(behind)} last changed — confirm it "
                    f"still describes the current version",
                )
        stages.append(Stage(spec=spec, verdict=verdict, artifacts=artifacts))
    return stages


def next_stage(stages: "list[Stage]") -> "Stage | None":
    """First stage that actually blocks, then the first advisory one.

    An mtime advisory must not outrank a stage with nothing on disk, or the
    build gets sent to re-derive a bible when what it is missing is a scene.
    """
    for wanted in (BLOCKING, (STALE,)):
        for st in stages:
            if st.verdict.state in wanted:
                return st
    return None


def render(ch: Chapter, stages: "list[Stage]") -> str:
    if ch.work.id == ACCELERANDO:
        lines = [f"chapter {ch.nn} — rail status (config/rail.yaml)", ""]
    else:
        lines = [
            f"{ch.work.id} chapter {ch.nn} — rail status (config/rail.yaml)",
            f"  artifacts under {ch.work.root.relative_to(ROOT)}/",
            "",
        ]
    width = max(len(s.id) for s in stages)
    for i, st in enumerate(stages, 1):
        v = st.verdict
        mark = MARKS[v.state]
        lines.append(f" {mark} {i:>2} {st.id:<{width}}  {v.detail}")
        if v.note:
            lines.append(f" {'':6} {'':>2} {'':<{width}}  ↳ {v.note}")

    lines += ["", d16_arithmetic(ch)]

    lines += ["", one_shot_distance(stages)]

    nxt = next_stage(stages)
    lines.append("")
    if not nxt:
        lines.append("NEXT: nothing — every stage is current and audited.")
    else:
        lines.append(f"NEXT ({nxt.id}): {nxt.spec['title']}")
        if nxt.spec.get("actor") == "agent":
            # The rule file already says never block on the operator, and an
            # agent still stopped at ch05 classify to ask whether to continue.
            # The instruction has to be where the decision is made — in the
            # output the agent is acting on, not only in a document it read.
            lines.append(
                "  yours to do now, unattended. Decide per item and write the "
                "decision down; a generator producing judgment-shaped output is "
                "the violation this stage exists to prevent."
            )
            lines.append(
                "  do not ask whether to proceed — there is no approval to "
                "collect, and a run that pauses for one has already failed the "
                "one-shot target. Operator review is asynchronous."
            )
        command = ch.expand_command(str(nxt.spec.get("command") or "")).strip()
        lines += [f"  {line}" for line in command.splitlines()]
        if nxt.spec.get("gate"):
            lines.append("  gate: " + ch.expand_command(nxt.spec["gate"]).strip())
        if nxt.spec.get("rules"):
            lines.append("  rules: " + ", ".join(nxt.spec["rules"]) + " (see rules/)")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--work",
        default=ACCELERANDO,
        help="workbook id (default accelerando). Other ids live under works/<id>/",
    )
    ap.add_argument("chapter", type=int)
    ap.add_argument("--json", action="store_true", help="machine-readable status")
    args = ap.parse_args()

    rail = yaml.safe_load(RAIL.read_text())
    ch = Chapter(args.chapter, args.work)
    stages = evaluate(ch, rail)

    if args.json:
        nxt = next_stage(stages)
        print(
            json.dumps(
                {
                    "work": ch.work.id,
                    "chapter": ch.n,
                    "stages": [
                        {
                            "id": s.id,
                            "state": s.verdict.state,
                            "detail": s.verdict.detail,
                            "note": s.verdict.note,
                        }
                        for s in stages
                    ],
                    "images_needed": _images_needed(ch),
                    "next": nxt.id if nxt else None,
                    "next_command": ch.expand_command(str(nxt.spec.get("command") or "")).strip()
                    if nxt
                    else None,
                },
                indent=2,
            )
        )
    else:
        print(render(ch, stages))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
