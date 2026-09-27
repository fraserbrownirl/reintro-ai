"""Run every case under `cases/` against the gate it is about.

A case is a directory holding the smallest artifact that provokes a verdict,
plus `expect.yaml` saying which gate should say what:

    rule: R5
    why: A chapter that defers a tenth of its judgment has not been classified.
    gate: scripts/bucket_fidelity_check.py
    args: ["{case}/buckets.yaml"]
    verdict: fail            # or pass
    matches: "needs_review .* shipped unjudged"

This is the contribution unit for the rule set: propose the rule record and a
case that fails before the change and passes after. No novel text, no API key
and no rendered media — a case that needs those belongs in a different suite.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "cases"


def _cases() -> list[Path]:
    return sorted(CASES.glob("*/*/expect.yaml"))


def _label(path: Path) -> str:
    return f"{path.parent.parent.name}/{path.parent.name}"


@pytest.mark.parametrize("expect_path", _cases(), ids=_label)
def test_case(expect_path: Path):
    spec = yaml.safe_load(expect_path.read_text())
    case = expect_path.parent.relative_to(ROOT)
    args = [str(a).format(case=case) for a in spec.get("args") or []]

    run = subprocess.run(
        [sys.executable, str(ROOT / spec["gate"]), *args],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    output = run.stdout + run.stderr
    failed = run.returncode != 0

    want_fail = spec["verdict"] == "fail"
    assert failed == want_fail, (
        f"{_label(expect_path)} ({spec['rule']}): expected {spec['verdict']}, "
        f"got exit {run.returncode}\n{output}"
    )
    if spec.get("matches"):
        assert re.search(spec["matches"], output), (
            f"{_label(expect_path)} ({spec['rule']}): verdict was right but the "
            f"message did not explain it — wanted /{spec['matches']}/\n{output}"
        )


def test_every_case_declares_the_rule_it_is_about():
    """A case with no rule is a regression test, not a statement about the craft."""
    for path in _cases():
        spec = yaml.safe_load(path.read_text())
        for field in ("rule", "why", "gate", "verdict"):
            assert spec.get(field), f"{_label(path)}: missing {field}"
        assert spec["verdict"] in ("pass", "fail"), _label(path)


def test_cases_exist():
    assert _cases(), "no cases — the rule set has no executable examples"
