"""Cross-model failure routing in the stills queue.

A generation failure (moderation refusal, connection death) is a routing
event: the plate must be re-served to a model that has not refused it, and
never back to one that has. Runs against a temp repo root — no novel text,
no media.
"""

from __future__ import annotations

import json

import pytest
import yaml

import stills_queue


CH = 99


@pytest.fixture()
def queue_root(tmp_path, monkeypatch):
    (tmp_path / "movie").mkdir()
    (tmp_path / f"out/ch{CH}/stills").mkdir(parents=True)
    plates = {
        "plates": [
            {
                "id": "plate_S1_1",
                "prompt": "first",
                "reference_images": [],
                "still_path": f"out/ch{CH}/stills/plate_S1_1.png",
            },
            {
                "id": "plate_S2_1",
                "prompt": "second",
                "reference_images": [],
                "still_path": f"out/ch{CH}/stills/plate_S2_1.png",
            },
        ]
    }
    (tmp_path / f"movie/ch{CH}_plates.yaml").write_text(yaml.safe_dump(plates))
    monkeypatch.setattr(stills_queue, "ROOT", tmp_path)
    return tmp_path


def _out(capsys) -> dict:
    return json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def test_fresh_plates_served_before_retries(queue_root, capsys):
    stills_queue.cmd_fail(CH, "plate_S1_1", "moderation", "grok")
    stills_queue.cmd_next(CH, "w1", "composer")
    assert _out(capsys)["id"] == "plate_S2_1"


def test_refusing_model_never_gets_the_plate_back(queue_root, capsys):
    stills_queue.cmd_fail(CH, "plate_S1_1", "moderation", "grok")
    (queue_root / f"out/ch{CH}/stills/plate_S2_1.png").write_bytes(b"x")
    stills_queue.cmd_next(CH, "w1", "grok")
    served = _out(capsys)
    assert "id" not in served
    assert served["done"] is False  # the failed plate is still owed to others


def test_other_model_picks_up_the_refused_plate(queue_root, capsys):
    stills_queue.cmd_fail(CH, "plate_S1_1", "moderation", "grok")
    (queue_root / f"out/ch{CH}/stills/plate_S2_1.png").write_bytes(b"x")
    stills_queue.cmd_next(CH, "w2", "composer")
    served = _out(capsys)
    assert served["id"] == "plate_S1_1"
    assert served["retry_after_refusal_by"] == ["grok"]


def test_later_plate_is_not_served_without_the_place_still(queue_root, capsys):
    plates = {
        "plates": [
            {
                "id": "plate_S1_1",
                "prompt": "the field",
                "scene": "sc_field",
                "anchor": True,
                "source_unit_n": 1,
                "reference_images": [],
                "still_path": f"out/ch{CH}/stills/plate_S1_1.png",
            },
            {
                "id": "plate_S2_1",
                "prompt": "a fresh roll",
                "scene": "sc_field",
                "anchor": True,
                "anchor_reason": "the crowd stands",
                "source_unit_n": 2,
                "reference_images": [],
                "still_path": f"out/ch{CH}/stills/plate_S2_1.png",
            },
        ]
    }
    (queue_root / f"movie/ch{CH}_plates.yaml").write_text(yaml.safe_dump(plates))
    stills_queue.cmd_next(CH, "w", "composer")
    served = _out(capsys)
    assert served["id"] == "plate_S1_1"
    (queue_root / f"out/ch{CH}/stills/plate_S1_1.png").write_bytes(b"x")
    stills_queue.cmd_next(CH, "w2", "composer")
    held = _out(capsys)
    assert "id" not in held
    assert held["free_rolls"] == 1
    assert held["done"] is False
    with pytest.raises(SystemExit):
        stills_queue.cmd_copy(CH, "asset.png", "plate_S2_1")


def test_parentless_plate_is_not_copied_even_with_the_anchor_ref(queue_root, capsys):
    plates = {
        "plates": [
            {
                "id": "plate_S1_1",
                "prompt": "the field",
                "scene": "sc_field",
                "anchor": True,
                "source_unit_n": 1,
                "reference_images": [],
                "still_path": f"out/ch{CH}/stills/plate_S1_1.png",
            },
            {
                "id": "plate_S2_1",
                "prompt": "a later angle",
                "scene": "sc_field",
                "source_unit_n": 2,
                "reference_images": [f"out/ch{CH}/stills/plate_S1_1.png"],
                "still_path": f"out/ch{CH}/stills/plate_S2_1.png",
            },
        ]
    }
    (queue_root / f"movie/ch{CH}_plates.yaml").write_text(yaml.safe_dump(plates))
    (queue_root / f"out/ch{CH}/stills/plate_S1_1.png").write_bytes(b"x")
    stills_queue.cmd_next(CH, "w", "composer")
    held = _out(capsys)
    assert "id" not in held
    assert held["free_rolls"] == 1
    with pytest.raises(SystemExit, match="derived_from"):
        stills_queue.cmd_copy(CH, "asset.png", "plate_S2_1")


def test_plate_refused_by_every_model_parks_until_retry_failed(
    queue_root, capsys
):
    stills_queue.cmd_fail(CH, "plate_S1_1", "moderation", "grok")
    stills_queue.cmd_fail(CH, "plate_S1_1", "moderation", "composer")
    (queue_root / f"out/ch{CH}/stills/plate_S2_1.png").write_bytes(b"x")
    for model in ("grok", "composer"):
        stills_queue.cmd_next(CH, "w", model)
        assert "id" not in _out(capsys)
    stills_queue.cmd_retry_failed(CH)
    capsys.readouterr()
    stills_queue.cmd_next(CH, "w", "grok")
    assert _out(capsys)["id"] == "plate_S1_1"
