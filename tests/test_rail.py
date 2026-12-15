"""The rail describes something that exists and can be run.

`config/rail.yaml` is what tells an agent what to do next, so a stale command or
a stage naming a script nobody kept is worse than no rail at all: it sends the
build somewhere confidently wrong.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

import chapter_status

ROOT = Path(__file__).resolve().parents[1]
RAIL = yaml.safe_load((ROOT / "config" / "rail.yaml").read_text())
STAGES = RAIL["stages"]
IDS = [s["id"] for s in STAGES]


@pytest.mark.parametrize("stage", STAGES, ids=IDS)
def test_stage_is_complete(stage):
    assert stage.get("title"), f"{stage['id']} has no title"
    assert stage.get("produces"), f"{stage['id']} produces nothing checkable"
    assert stage.get("command"), f"{stage['id']} has no command or instruction"


@pytest.mark.parametrize("stage", STAGES, ids=IDS)
def test_dependencies_come_earlier(stage):
    """Staleness only means anything if the order is a real ordering."""
    for dep in stage.get("depends_on") or []:
        assert dep in IDS, f"{stage['id']} depends on unknown stage {dep}"
        assert IDS.index(dep) < IDS.index(stage["id"]), f"{stage['id']} → {dep}"


@pytest.mark.parametrize("stage", STAGES, ids=IDS)
def test_named_scripts_exist(stage):
    text = f"{stage.get('command', '')} {stage.get('gate', '')}"
    for script in re.findall(r"scripts/[\w_]+\.py", text):
        assert (ROOT / script).is_file(), f"{stage['id']} names missing {script}"


def _invocations(stage: dict) -> "list[tuple[str, list[str]]]":
    """(script, flags) for each command line in a stage, comments stripped."""
    found = []
    for text in (stage.get("command") or "", stage.get("gate") or ""):
        for line in text.splitlines():
            line = line.split("#")[0]
            script = re.search(r"scripts/([\w_]+\.py)", line)
            if script:
                found.append((script.group(1), re.findall(r"--[\w-]+", line)))
            elif found and line.strip().startswith("--"):
                # A folded command continues onto the next line.
                found[-1][1].extend(re.findall(r"--[\w-]+", line))
    return found


@pytest.mark.parametrize("stage", STAGES, ids=IDS)
def test_commands_are_actually_runnable(stage):
    """Every flag the rail types must exist on the script it types it at.

    The rail is what an agent runs instead of being briefed, so a stale flag in
    it is worse than no rail: the agent is confidently sent to a command that
    cannot work, and has to improvise exactly the judgment the rail existed to
    carry. Three commands had drifted when this test was written.
    """
    import subprocess
    import sys

    for script, flags in _invocations(stage):
        help_text = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / script), "--help"],
            capture_output=True,
            text=True,
            cwd=ROOT,
        ).stdout
        for flag in flags:
            assert flag in help_text, f"{stage['id']}: {script} has no {flag}"


@pytest.mark.parametrize("stage", STAGES, ids=IDS)
def test_rules_resolve_to_registry_records(stage):
    import rules_registry

    known = {r.id for r in rules_registry.load_rules()}
    for rid in stage.get("rules") or []:
        assert rid in known, f"{stage['id']} cites unknown rule {rid}"


def test_status_reports_every_stage_for_an_empty_chapter():
    """An unstarted chapter is all todo and points at the first stage."""
    ch = chapter_status.Chapter(99)
    stages = chapter_status.evaluate(ch, RAIL)
    assert [s.id for s in stages] == IDS
    # No published page means there is no screen to render. Every other stage
    # of an unstarted chapter is still waiting on its artifact.
    states = {s.id: s.verdict.state for s in stages}
    assert states["figures"] == chapter_status.OK
    # No chapter text on disk. Segment is blocked, not a todo the run should invent.
    assert states["segment"] == chapter_status.BLOCKED
    assert {state for sid, state in states.items() if sid not in ("figures", "segment")} == {
        chapter_status.TODO
    }
    nxt = chapter_status.next_stage(stages)
    assert nxt.id == "segment"
    payload = chapter_status.status_payload(ch, stages)
    assert payload["blocked"] == "no source"
    assert payload["next_actor"] == "script"
    assert payload["next_command"] is None


def test_unaudited_tip_outranks_an_earlier_short_stage():
    """A published movie with no audit is the release check, not a return to harvest."""
    plates = chapter_status.Stage(
        spec={"id": "plates"},
        verdict=chapter_status.Verdict(chapter_status.SHORT, "short harvest"),
    )
    master = chapter_status.Stage(
        spec={"id": "master"},
        verdict=chapter_status.Verdict(chapter_status.OK, "pinned"),
    )
    audit = chapter_status.Stage(
        spec={"id": "audit"},
        verdict=chapter_status.Verdict(chapter_status.TODO, "no audit"),
    )
    assert chapter_status.next_stage([plates, master, audit]).id == "audit"


def test_missing_master_still_comes_before_the_audit():
    plates = chapter_status.Stage(
        spec={"id": "plates"},
        verdict=chapter_status.Verdict(chapter_status.SHORT, "short harvest"),
    )
    master = chapter_status.Stage(
        spec={"id": "master"},
        verdict=chapter_status.Verdict(chapter_status.TODO, "no master"),
    )
    audit = chapter_status.Stage(
        spec={"id": "audit"},
        verdict=chapter_status.Verdict(chapter_status.TODO, "no audit"),
    )
    assert chapter_status.next_stage([plates, master, audit]).id == "plates"


def test_framing_short_outranks_the_audit():
    """Parentless stills are not past framing, so the audit does not go first."""
    plates = chapter_status.Stage(
        spec={"id": "plates"},
        verdict=chapter_status.Verdict(chapter_status.SHORT, "short harvest"),
    )
    framing = chapter_status.Stage(
        spec={"id": "framing"},
        verdict=chapter_status.Verdict(chapter_status.SHORT, "parentless"),
    )
    master = chapter_status.Stage(
        spec={"id": "master"},
        verdict=chapter_status.Verdict(chapter_status.OK, "pinned"),
    )
    audit = chapter_status.Stage(
        spec={"id": "audit"},
        verdict=chapter_status.Verdict(chapter_status.TODO, "no audit"),
    )
    assert chapter_status.next_stage([plates, framing, master, audit]).id == "framing"


def test_advisory_staleness_never_outranks_a_missing_artifact():
    """An mtime hint must not send the build past a stage with nothing on disk."""
    stale = chapter_status.Stage(
        spec={"id": "a"}, verdict=chapter_status.Verdict(chapter_status.STALE, "")
    )
    missing = chapter_status.Stage(
        spec={"id": "b"}, verdict=chapter_status.Verdict(chapter_status.TODO, "")
    )
    assert chapter_status.next_stage([stale, missing]).id == "b"


@pytest.mark.parametrize("stage", STAGES, ids=IDS)
def test_no_stage_needs_a_human(stage):
    """The north star, as an invariant.

    A script goes in and a movie comes out in one unattended pass, so every
    stage is run either by a command or by the agent. The moment a stage needs
    the operator, the pipeline is not one-shottable and the fix is a rule, gate
    or script — never a line in a brief.
    """
    assert stage.get("actor") in ("script", "agent"), stage["id"]


RAIL_SCRIPTS = sorted(
    {script for stage in STAGES for script, _ in _invocations(stage)}
)


@pytest.mark.parametrize("script", RAIL_SCRIPTS)
def test_no_rail_script_defaults_to_a_chapter(script):
    """A stage script may not silently pick a chapter for you.

    `segment_chapter.py --chapter 5` wrote ch05's spans into ch01's segments
    file because `--out` defaulted to ch01; `render_local_tts.py` defaulted to
    ch04's buckets; `bucket_fidelity_check.py` would PASS ch01 while you
    believed it had cleared ch05. Same class every time: a default that names
    one chapter's artifact is a landmine for every other chapter, and the
    damage is silent because the run succeeds.
    """
    import ast

    source = (ROOT / "scripts" / script).read_text()
    offenders = []
    for node in ast.walk(ast.parse(source)):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_argument"
        ):
            continue
        for kw in node.keywords:
            if kw.arg != "default":
                continue
            literal = "".join(
                n.value
                for n in ast.walk(kw.value)
                if isinstance(n, ast.Constant) and isinstance(n.value, str)
            )
            if re.search(r"ch\d{2}[_/]", literal):
                offenders.append(literal)
    assert not offenders, f"{script} defaults to {offenders} — derive from --chapter"


def test_judgment_stages_are_marked_as_judgment():
    """Classification, scenery, cut and audit are judged, not generated.

    Marking one of these `script` would be the "judgment is not generatable"
    violation written into the rail itself.
    """
    judged = {s["id"] for s in STAGES if s.get("actor") == "agent"}
    assert {"classify", "scenery", "cut", "audit"} <= judged


@pytest.mark.parametrize(
    "stage", [s for s in STAGES if s.get("actor") == "agent"], ids=lambda s: s["id"]
)
def test_judgment_stages_name_where_their_output_goes(stage):
    """An agent stage must state the file its judgment writes.

    ch05 classify stalled here: the rail said "an agent judges each sheet" but
    never named `batch_K_out.json`, so the only way to learn the contract was to
    read ch03's directory. A stage whose output path lives in precedent rather
    than in the rail is a stage an agent has to guess at or ask about, and
    asking fails the one-shot target.
    """
    command = stage["command"]
    missing = []
    for pattern in stage["produces"]:
        # Longest literal run in the glob — `docs/audits/ch{NN}_*.md` has to be
        # satisfiable by prose naming `docs/audits/ch{NN}_<YYYY-MM-DD>.md`.
        literal = max(re.split(r"\*+", pattern), key=len)
        if literal not in command:
            missing.append(pattern)
    assert not missing, (
        f"{stage['id']} produces {missing} but its command never names them — "
        "say the output path in the rail instead of leaving it to precedent"
    )


def test_audit_that_skips_the_cut_stays_short(tmp_path, monkeypatch):
    """A trace that never compared a frame to the one before it is not an audit.

    The place sheets are a different question. The gauge stays on the audit
    until every cut has a row.
    """
    monkeypatch.setattr(chapter_status, "ROOT", tmp_path)
    import workroot

    monkeypatch.setattr(workroot, "REPO", tmp_path)
    root = tmp_path / "works" / "demo"
    movie = root / "movie"
    audits = root / "docs" / "audits"
    movie.mkdir(parents=True)
    audits.mkdir(parents=True)
    (root / "work.yaml").write_text("id: demo\n")
    plates = movie / "ch01_plates.yaml"
    plates.write_text(
        yaml.safe_dump(
            {
                "plates": [
                    {"id": "plate_a", "scene": "sc"},
                    {"id": "plate_b", "scene": "sc"},
                ]
            }
        )
    )
    cut = movie / "cut.yaml"
    cut.write_text(
        yaml.safe_dump(
            {
                "plates": str(plates),
                "shots": [
                    {"plate_id": "plate_a", "at_offset_seconds": 0, "hold_seconds": 4},
                    {"plate_id": "plate_b", "at_offset_seconds": 4, "hold_seconds": 4},
                ],
            }
        )
    )
    (movie / "ch01_master.yaml").write_text(
        yaml.safe_dump({"segments": [{"cut": str(cut)}]})
    )
    (audits / "ch01_2026-10-04.md").write_text("# audit\n\nOpened the place sheets.\n")
    ch = chapter_status.Chapter(1, "demo")
    verdict = chapter_status._audit(ch, {"id": "audit"})
    assert verdict is not None
    assert verdict.state == chapter_status.SHORT
    assert "Continuity" in (verdict.note or "")


def test_missing_unit_spans_names_the_hole():
    assert chapter_status.missing_unit_spans(10, [(1, 4), (8, 10)]) == [(5, 7)]
    assert chapter_status.missing_unit_spans(4, [(1, 4)]) == []


def test_partial_cut_stays_short(tmp_path, monkeypatch):
    """A segment file is not a finished cut. The spans it skips stay owed.

    Stopping to describe that failure is how a chapter run ended with no movie.
    The gauge has to name the hole and keep the stage blocking.
    """
    monkeypatch.setattr(chapter_status, "ROOT", tmp_path)
    monkeypatch.setattr(chapter_status, "RAIL", tmp_path / "rail.yaml")
    import workroot

    monkeypatch.setattr(workroot, "REPO", tmp_path)
    root = tmp_path / "works" / "demo"
    (root / "movie").mkdir(parents=True)
    (root / "work.yaml").write_text("id: demo\nchapters: {1: {source: source/chapter-1.txt}}\n")
    units = [{"id": f"u{n}", "bucket": "narration", "text": "A line."} for n in range(1, 11)]
    (root / "movie" / "ch01_buckets_v1.yaml").write_text(
        yaml.safe_dump({"units": units})
    )
    (root / "movie" / "ch01_fresh_s001-004_cut_v1.yaml").write_text(
        yaml.safe_dump({"unit_range": [1, 4], "shots": [{"plate_id": "plate_S1_1", "why": "arrive"}]})
    )
    ch = chapter_status.Chapter(1, "demo")
    verdict = chapter_status._cut(ch, {"id": "cut"})
    assert verdict is not None
    assert verdict.state == chapter_status.SHORT
    assert "S5–S10" in (verdict.note or "")
    assert "Stay in the stage" in (verdict.note or "")
    assert "do not thin the harvest" in (verdict.note or "")
