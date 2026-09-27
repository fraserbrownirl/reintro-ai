"""A workbook's dialog cast wins over Accelerando's unit ids."""

from pathlib import Path

import yaml

from render_venice_tts import assign_speaker


def test_workbook_unit_id_does_not_inherit_accelerando_speaker(tmp_path: Path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "dialog_cast.yaml").write_text(
        yaml.safe_dump({"by_unit_id": {"ch01_u0233": "gladias"}})
    )
    unit = {
        "id": "ch01_u0233",
        "bucket": "dialog",
        "text": '"Wait, is that a new screed from the Arctic Emperor?"',
    }
    assert assign_speaker(unit, dialog_root=tmp_path) == "gladias"


def test_workbook_without_a_cast_row_does_not_guess_an_accelerando_voice(tmp_path: Path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "dialog_cast.yaml").write_text(
        yaml.safe_dump({"by_unit_id": {}})
    )
    unit = {
        "id": "ch01_u0233",
        "bucket": "dialog",
        "text": '"Wait, is that a new screed from the Arctic Emperor?"',
    }
    try:
        assign_speaker(unit, dialog_root=tmp_path)
    except SystemExit:
        return
    raise AssertionError("missing workbook cast row fell through to a guessed speaker")
