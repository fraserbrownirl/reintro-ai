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
import contextlib
import io
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Callable

import yaml

from say_voices import assignment_errors, installed_names
from thresholds import threshold
from workroot import ACCELERANDO, resolve_work

ROOT = Path(__file__).resolve().parents[1]
RAIL = ROOT / "config" / "rail.yaml"

TODO = "todo"
OK = "ok"
STALE = "stale"
SHORT = "short"
BLOCKED = "blocked"

MARKS = {
    OK: "ok    ",
    TODO: "todo  ",
    STALE: "check ",
    SHORT: "SHORT ",
    BLOCKED: "BLOCK ",
}

# What blocks the build, in the order the rail cares about. `stale` is advisory:
# it is an mtime observation, which is evidence that something upstream moved,
# not proof the output is wrong. `blocked` is a missing source: the run cannot
# invent the chapter text, so it stops instead of starting the stage.
BLOCKING = (BLOCKED, TODO, SHORT)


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


def source_path(ch: "Chapter") -> Path:
    """Where this chapter's text would be, whether or not the file is there."""
    if ch.work.id == ACCELERANDO:
        return ROOT / "source" / "accelerando.txt"
    chapters = ch.work.spec().get("chapters") or {}
    entry = chapters.get(ch.n) or chapters.get(str(ch.n)) or {}
    rel = entry.get("source") or f"source/chapter-{ch.n}.txt"
    path = Path(rel)
    return path if path.is_absolute() else ch.work.root / path


def check(stage_id: str):
    def wrap(fn: "Check") -> "Check":
        CHECKS[stage_id] = fn
        return fn

    return wrap


@check("segment")
def _segment(ch: Chapter, spec: dict) -> "Verdict | None":
    if ch.paths("data/ch{NN}_segments.json"):
        return None
    src = source_path(ch)
    if src.is_file():
        return None
    try:
        shown = src.relative_to(ROOT)
    except ValueError:
        shown = src
    return Verdict(BLOCKED, f"no source at {shown}", "no source")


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


@check("figures")
def _figures(ch: Chapter, spec: dict) -> "Verdict | None":
    """A published page that draws screens owes those screens, rendered."""
    html = ch.work.root / "source" / f"chapter-{ch.n}.html"
    spec_doc = ch.work.spec()
    chapters = spec_doc.get("chapters") or {}
    entry = chapters.get(ch.n) or chapters.get(str(ch.n)) or {}
    origin = entry.get("origin") or ""
    manifest = ch.work.root / "data" / f"source_figures_ch{ch.nn}.yaml"
    if not html.is_file() and not origin:
        return Verdict(OK, "no published page")
    if not manifest.is_file():
        return Verdict(
            SHORT,
            "published page not harvested",
            "the page draws screens the prose addresses — render them with "
            "harvest_source_figures.py",
        )
    doc = read_yaml(manifest)
    figures = doc.get("figures") or []
    missing = []
    for fig in figures:
        rel = str(fig.get("still_path") or "")
        still = (ROOT / rel) if rel else None
        if still is None or not still.is_file():
            missing.append(fig.get("plate_id") or rel)
    if missing:
        return Verdict(
            SHORT,
            f"{len(figures) - len(missing)}/{len(figures)} source screens rendered",
            f"missing still for {', '.join(missing)}",
        )
    return Verdict(OK, f"{len(figures)} source screen(s)")


@check("voice")
def _voice(ch: Chapter, spec: dict) -> "Verdict | None":
    """A cast file can exist and still be the compact synthesizer.

    P12 seats the voice from config/say_voices.yaml. Presence of the YAML is
    not that seating: Kathy passes a file listing and fails a listener.
    """
    cast_path = ch.work.root / "data" / "voice_cast.yaml"
    if not cast_path.is_file():
        return None
    cast = read_yaml(cast_path)
    voices = cast.get("voices") or {}
    models = {
        (v.get("model") or cast.get("default_model") or cast.get("provider"))
        for v in voices.values()
        if isinstance(v, dict)
    }
    if "macos_say" not in models:
        return None
    try:
        seated = installed_names()
    except RuntimeError as exc:
        return Verdict(SHORT, "say voices", str(exc))
    errors = assignment_errors(cast, seated)
    if not errors:
        return Verdict(OK, f"{len(voices)} speakers on the say catalog")
    return Verdict(SHORT, f"{len(errors)} speaker(s) off the say catalog", errors[0])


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


def missing_unit_spans(last: int, spans: "list[tuple[int, int]]") -> "list[tuple[int, int]]":
    """Units 1..last that no segment cut claims. A partial chapter is not a cut."""
    covered = [False] * (last + 1)
    for lo, hi in spans:
        for n in range(max(1, int(lo)), min(last, int(hi)) + 1):
            covered[n] = True
    missing: "list[tuple[int, int]]" = []
    n = 1
    while n <= last:
        if covered[n]:
            n += 1
            continue
        start = n
        while n <= last and not covered[n]:
            n += 1
        missing.append((start, n - 1))
    return missing


def _format_spans(spans: "list[tuple[int, int]]") -> str:
    return ", ".join(f"S{lo}–S{hi}" if lo != hi else f"S{lo}" for lo, hi in spans)


def tip_cut_paths(ch: "Chapter") -> "list[Path]":
    """The cuts that are the tip: the master pin, or the newest file per span.

    Older `_v1` files stay on disk beside the pin. Without a master, a later
    version of the same span replaces the earlier one; a span with no file is
    still owed.
    """
    if ch.pinned_cut_paths:
        return ch.pinned_cut_paths
    best: dict[tuple, tuple[int, Path]] = {}
    for path in ch.paths("movie/ch{NN}_fresh_*_cut_v*.yaml"):
        match = re.search(r"_v(\d+)$", path.stem)
        version = int(match.group(1)) if match else 0
        doc = read_yaml(path)
        span = tuple(doc.get("unit_range") or [])
        key = span if len(span) == 2 else (path.stem,)
        prev = best.get(key)
        if prev is None or version >= prev[0]:
            best[key] = (version, path)
    return [path for _version, path in best.values()]


def _cut_error_digest(errors: "list[str]") -> str:
    spoken = [e for e in errors if e.startswith("spoken units")]
    gaps = [e for e in errors if e.startswith("gap/")]
    bits: list[str] = []
    if spoken:
        bits.append(spoken[0])
    if gaps:
        bits.append(f"{len(gaps)} gap(s); {gaps[0]}")
    other = [
        e
        for e in errors
        if e not in spoken and not e.startswith("gap/")
    ]
    if other:
        bits.append(other[0])
    return "; ".join(bits)


def _validate_cut_quiet(path: Path) -> "list[str]":
    import validate_cut

    with contextlib.redirect_stdout(io.StringIO()):
        return validate_cut.validate(path)


CONTINUE_CUT = (
    "A failing or partial cut is still the cut. Derive a same-scene angle "
    "onto every uncovered stretch, reseat, and validate again. Stay in the "
    "stage until that is done. Do not report the failure and stop, and do "
    "not thin the harvest to produce a file sooner."
)


@check("cut")
def _cut(ch: Chapter, spec: dict) -> "Verdict | None":
    paths = tip_cut_paths(ch)
    if not paths:
        return None
    cuts = [read_yaml(p) for p in paths]
    # A master pin is the tip that already shipped. Re-probing it on every
    # status would turn a finished chapter red whenever the gate grew, and
    # the run would stop to report that. An unpinned cut is still in progress:
    # a span with no file, or a file the gate rejects, is the rest of the stage.
    if not ch.pinned_cut_paths:
        spans = []
        for cut, path in zip(cuts, paths):
            span = cut.get("unit_range") or []
            if len(span) != 2:
                return Verdict(
                    SHORT,
                    path.name,
                    f"{path.name} has no unit_range. {CONTINUE_CUT}",
                )
            spans.append((int(span[0]), int(span[1])))
        last = len(ch.buckets)
        missing = missing_unit_spans(last, spans) if last else []
        problems: list[str] = []
        if missing:
            problems.append(f"no segment cut for {_format_spans(missing)}")
        for path in paths:
            try:
                errors = _validate_cut_quiet(path)
            except Exception as exc:
                problems.append(f"{path.name}: {exc.__class__.__name__}: {exc}")
                continue
            if errors:
                problems.append(f"{path.name}: {_cut_error_digest(errors)}")
        detail = (
            f"{len(cuts)} segment(s), "
            f"{sum(len(c.get('shots') or []) for c in cuts)} shots"
        )
        if problems:
            shown = "; ".join(problems)
            if len(shown) > 500:
                shown = shown[:497] + "…"
            return Verdict(SHORT, detail, f"{shown}. {CONTINUE_CUT}")
    shots = [s for c in cuts for s in (c.get("shots") or [])]
    images = {s.get("plate_id") for s in shots}
    detail = f"{len(cuts)} segment(s), {len(shots)} shots, {len(images)} distinct images"
    scaffolded = [c for c in cuts if "author_directed_cut" in str(c.get("authored_by"))]
    if len(images) < len(shots):
        return Verdict(
            SHORT,
            detail,
            f"D16: {len(shots) - len(images)} shot(s) reuse an image already on screen. "
            f"{CONTINUE_CUT}",
        )
    if scaffolded:
        return Verdict(
            SHORT,
            detail,
            f"{len(scaffolded)} cut(s) still stamped by the scaffold author — a "
            f"scaffold is not a directed tip cut. {CONTINUE_CUT}",
        )
    manifest = read_yaml(ch.work.root / "data" / f"source_figures_ch{ch.nn}.yaml")
    unseated = [
        fig.get("plate_id")
        for fig in (manifest.get("figures") or [])
        if fig.get("plate_id") and not fig.get("same_as") and fig.get("plate_id") not in images
    ]
    if unseated:
        return Verdict(
            SHORT,
            detail,
            f"source screen(s) not in the cut: {', '.join(unseated)} — "
            f"harvest_source_figures.py seats the page's own picture. {CONTINUE_CUT}",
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
    current = ch.work.root / "chapters" / f"ch{ch.nn}" / "CURRENT"
    published = None
    if current.is_file():
        version = current.read_text().strip()
        candidate = ch.work.root / "chapters" / f"ch{ch.nn}" / version / "chapter.mp4"
        if candidate.is_file():
            published = candidate
    video = [published] if published else ch.paths("out/video/ch{NN}_master.mp4")
    if not traces:
        return Verdict(
            TODO,
            "no audit on record",
            "a tip nobody audited is an incomplete build, not a finished one",
        )
    newest = max(t.stat().st_mtime for t in traces)
    newest_trace = max(traces, key=lambda p: p.stat().st_mtime)
    if video and newest < video[0].stat().st_mtime:
        return Verdict(
            STALE,
            f"newest audit {newest_trace.name}",
            "the tip was reassembled after its last audit",
        )
    masters = ch.paths("movie/ch{NN}_master.yaml")
    if masters:
        from validate_audit_continuity import coverage_errors

        frames = ch.paths("out/ch{NN}/watch/frames/manifest.yaml")
        errors = coverage_errors(
            masters[0], newest_trace, frames[0] if frames else None
        )
        if errors:
            hint = (
                "cite every extracted frame id"
                if any("frame" in err for err in errors)
                else "open every watch pairs/ image and write one Continuity row per cut"
            )
            return Verdict(
                SHORT,
                f"{newest_trace.name} skips the cut-to-cut look",
                errors[0] + " — " + hint,
            )
    return Verdict(OK, f"{len(traces)} audit(s) on record")


@check("framing")
def _framing(ch: Chapter, spec: dict) -> "Verdict | None":
    """A later still with no parent is not past framing.

    The derivation gate already fails these plates. This check is what the
    runner reads, so a red derivation is not skipped on the way to the audit.
    """
    plates = ch.plates
    if not plates:
        return None
    anchored = {
        str(p.get("scene"))
        for p in plates
        if p.get("anchor") and p.get("scene")
    }
    parentless = []
    for p in plates:
        if p.get("anchor") or p.get("derived_from"):
            continue
        if p.get("screen") is True:
            continue
        if (p.get("inventory_kind") or "") == "source_figure":
            continue
        if str(p.get("scene") or "") not in anchored:
            continue
        parentless.append(p["id"])
    if not parentless:
        return None
    sample = ", ".join(parentless[:3])
    return Verdict(
        SHORT,
        f"{len(parentless)} parentless plate(s)",
        f"{sample} has no derived_from — derive it from the scene's first still "
        f"before the cut (R-P2)",
    )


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
        "  every one of those is part of the movie. Do each completely. "
        "If one seems to need the operator, that gap is a missing rule or "
        "gate, not a question to ask and not a reason to ship short",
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
        # about a version that no longer exists. A cut stage's history of
        # earlier versions is not the tip — the master pins the cuts that
        # are the output, and an old v1 must not keep the stage stale after
        # the pin was rewritten.
        clock = artifacts
        if spec["id"] == "cut" and ch.pinned_cut_paths:
            clock = ch.pinned_cut_paths
        # Bibles are one directory for the whole work. Another chapter's
        # character must not make this chapter look unharvested.
        if spec["id"] == "bibles" and artifacts:
            cast_doc = read_yaml(ch.work.root / "data" / "dialog_cast.yaml").get(
                "by_unit_id"
            ) or {}
            names = {
                name
                for unit_id, name in cast_doc.items()
                if str(unit_id).startswith(f"ch{ch.nn}_")
            }
            mine = [
                p
                for p in artifacts
                if p.name.endswith("_bible.yaml")
                and p.name[: -len("_bible.yaml")] in names
            ]
            if mine:
                clock = mine
        # An earlier audit of a previous tip is history. The stage is current
        # when the newest trace is newer than the master it reviews.
        if spec["id"] == "audit" and artifacts:
            clock = [max(artifacts, key=lambda p: p.stat().st_mtime)]
        if verdict.state == OK and clock:
            behind = [
                dep
                for dep in spec.get("depends_on") or []
                if newest(found.get(dep) or []) > oldest(clock)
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

    A published tip with no audit is the release check. An earlier short
    harvest does not postpone it: the audit is what decides whether that
    shortfall ships. A short framing stage does: parentless stills are not
    a finished movie, so the audit waits. Once the trace exists, the short
    stage is next again.
    """
    by_id = {s.id: s for s in stages}
    audit = by_id.get("audit")
    master = by_id.get("master")
    framing = by_id.get("framing")
    audit_blocks = (
        audit is not None
        and audit.verdict.state in BLOCKING
        and master is not None
        and master.verdict.state not in BLOCKING
    )
    # A parentless still is not a finished movie. The audit of that movie
    # waits until framing is actually past.
    if (
        audit_blocks
        and framing is not None
        and framing.verdict.state in BLOCKING
    ):
        return framing
    if audit_blocks:
        return audit
    for wanted in (BLOCKING, (STALE,)):
        for st in stages:
            if st.verdict.state in wanted:
                return st
    return None


def status_payload(ch: Chapter, stages: "list[Stage]") -> dict:
    """What the runner needs. The prose report is for a person; this is the loop."""
    nxt = next_stage(stages)
    blocked = "no source" if nxt and nxt.verdict.state == BLOCKED else None
    gate = ""
    if nxt and nxt.spec.get("gate") and not blocked:
        gate = ch.expand_command(str(nxt.spec["gate"])).strip()
    return {
        "work": ch.work.id,
        "chapter": ch.n,
        "stages": [
            {
                "id": s.id,
                "actor": s.spec.get("actor"),
                "state": s.verdict.state,
                "detail": s.verdict.detail,
                "note": s.verdict.note,
            }
            for s in stages
        ],
        "images_needed": _images_needed(ch),
        "next": nxt.id if nxt else None,
        "next_actor": (nxt.spec.get("actor") if nxt else None),
        "next_command": (
            ch.expand_command(str(nxt.spec.get("command") or "")).strip()
            if nxt and not blocked
            else None
        ),
        "next_gate": gate or None,
        "blocked": blocked,
    }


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
        if nxt.verdict.state == BLOCKED:
            lines.append(
                "  blocked: no source — the chapter text is not on disk. "
                "Stop. Do not invent it and do not start this stage."
            )
        elif nxt.spec.get("actor") == "agent":
            # The rule file already says never block on the operator, and an
            # agent still stopped at ch05 classify to ask whether to continue.
            # The instruction has to be where the decision is made — in the
            # output the agent is acting on, not only in a document it read.
            lines.append(
                "  This stage is yours. Do it completely: every item, every "
                "gate, every sheet it names. Decide per item and write the "
                "decision down. A generator producing judgment-shaped output "
                "is the violation this stage exists to prevent."
            )
            lines.append(
                "  Do not pause for approval; operator review is asynchronous. "
                "Do not shorten the stage to finish the turn. A file that "
                "exists because a check was skipped is not the movie."
            )
        if nxt.verdict.state != BLOCKED:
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
        print(json.dumps(status_payload(ch, stages), indent=2))
    else:
        print(render(ch, stages))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
