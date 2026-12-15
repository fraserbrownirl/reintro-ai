"""The runner takes script stages and stops where a person would have been asked."""

from __future__ import annotations

from pathlib import Path

import yaml

import chapter_status
import run_script_stages
import workroot


def _rail(tmp_path: Path, stages: list[dict]) -> Path:
    path = tmp_path / "rail.yaml"
    path.write_text(yaml.safe_dump({"stages": stages}))
    return path


def _point_at(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(chapter_status, "ROOT", tmp_path)
    monkeypatch.setattr(workroot, "REPO", tmp_path)


def test_runner_executes_script_stages_and_stops_before_judgment(
    tmp_path, monkeypatch, capsys
):
    _point_at(tmp_path, monkeypatch)
    rail = _rail(
        tmp_path,
        [
            {
                "id": "one",
                "title": "first script",
                "actor": "script",
                "produces": ["data/ch{NN}_a.txt"],
                "command": (
                    "python3 -c \"from pathlib import Path; "
                    "Path('data').mkdir(exist_ok=True); "
                    "Path('data/ch01_a.txt').write_text('a')\""
                ),
            },
            {
                "id": "two",
                "title": "second script",
                "actor": "script",
                "depends_on": ["one"],
                "produces": ["data/ch{NN}_b.txt"],
                "command": (
                    "python3 -c \"from pathlib import Path; "
                    "Path('data/ch01_b.txt').write_text('b')\""
                ),
                "gate": "python3 -c \"raise SystemExit(0)\"",
            },
            {
                "id": "judge",
                "title": "judgment",
                "actor": "agent",
                "depends_on": ["two"],
                "produces": ["data/ch{NN}_c.txt"],
                "command": (
                    "python3 -c \"from pathlib import Path; "
                    "Path('data/ch01_c.txt').write_text('ran')\""
                ),
            },
        ],
    )
    code = run_script_stages.run(1, rail=rail)
    out = capsys.readouterr().out
    assert code == 0
    assert "next: judge" in out
    assert (tmp_path / "data/ch01_a.txt").read_text() == "a"
    assert (tmp_path / "data/ch01_b.txt").read_text() == "b"
    assert not (tmp_path / "data/ch01_c.txt").exists()


def test_red_gate_stops_the_runner_before_the_next_stage(tmp_path, monkeypatch, capsys):
    _point_at(tmp_path, monkeypatch)
    rail = _rail(
        tmp_path,
        [
            {
                "id": "one",
                "title": "gated",
                "actor": "script",
                "produces": ["data/ch{NN}_a.txt"],
                "command": (
                    "python3 -c \"from pathlib import Path; "
                    "Path('data').mkdir(exist_ok=True); "
                    "Path('data/ch01_a.txt').write_text('a')\""
                ),
                "gate": "python3 -c \"raise SystemExit(1)\"",
            },
            {
                "id": "two",
                "title": "must not run",
                "actor": "script",
                "depends_on": ["one"],
                "produces": ["data/ch{NN}_b.txt"],
                "command": (
                    "python3 -c \"from pathlib import Path; "
                    "Path('data/ch01_b.txt').write_text('b')\""
                ),
            },
        ],
    )
    code = run_script_stages.run(1, rail=rail)
    assert code != 0
    assert "FAIL one gate" in capsys.readouterr().out
    assert (tmp_path / "data/ch01_a.txt").is_file()
    assert not (tmp_path / "data/ch01_b.txt").exists()
