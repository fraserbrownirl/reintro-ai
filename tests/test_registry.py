"""The rule and threshold registries hold together.

These run in CI so a contributor editing a rule finds out immediately whether
the change is well-formed, instead of discovering it in a chapter build.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
import rules_registry
import thresholds

ROOT = Path(__file__).resolve().parents[1]

RULES = rules_registry.load_rules()


def _run(script: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / script), *args],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )


def test_every_rule_is_well_formed():
    assert not rules_registry.validate(RULES)


def test_catalogs_are_compiled_not_hand_edited():
    """docs/*_catalog.json is a build artifact; drift means someone edited it."""
    done = _run("compile_rules.py")
    assert done.returncode == 0, done.stdout + done.stderr


def test_thresholds_are_wired_to_their_declared_consumers():
    done = _run("validate_thresholds.py")
    assert done.returncode == 0, done.stdout + done.stderr


def test_every_family_is_present():
    families = {r.family for r in RULES}
    assert families == {
        "classification",
        "director",
        "harvest",
        "audit",
        "framing",
    }


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.id)
def test_rule_names_a_gate_that_exists(rule):
    """A rule nothing enforces is documentation wearing a rule's number."""
    if rule.family == "audit":
        pytest.skip("audit classes are read by a reviewer, not run by a gate")
    assert rule.gates, f"{rule.id} names no gate"
    for gate in rule.gates:
        assert (ROOT / gate.split("::")[0]).exists(), gate


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.id)
def test_rule_renders_into_the_catalog_paragraph(rule):
    text = rules_registry.rule_text(rule)
    assert rule.statement.split(".")[0][:40] in text


def test_thresholds_record_what_they_guard():
    for name, entry in thresholds.all_entries().items():
        assert str(entry.get("guards") or "").strip(), f"{name} guards nothing"
        assert entry.get("set_by"), f"{name} has no provenance, not even 'unrecorded'"
        assert thresholds.threshold(name) == entry["value"]


def test_unknown_threshold_is_a_hard_error():
    """Silently defaulting a missing limit would make a gate pass by accident."""
    with pytest.raises(SystemExit):
        thresholds.threshold("nope.not.a.threshold")
