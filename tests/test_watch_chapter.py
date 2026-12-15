"""The watch lays the place, and each cut beside the frame before it."""

from __future__ import annotations

from pathlib import Path

import yaml
from PIL import Image

import watch_chapter


def test_sheet_puts_the_shot_beside_the_place(tmp_path, monkeypatch):
    monkeypatch.setattr(watch_chapter, "ROOT", tmp_path)
    stills = tmp_path / "out/ch01/stills"
    stills.mkdir(parents=True)
    Image.new("RGB", (80, 40), (20, 80, 20)).save(stills / "plate_open.png")
    Image.new("RGB", (80, 40), (80, 20, 20)).save(stills / "plate_later.png")
    plates = {
        "plates": [
            {
                "id": "plate_open",
                "scene": "sc_field",
                "anchor": True,
                "source_unit_n": 1,
                "stages_phrase": "the open field",
                "still_path": "out/ch01/stills/plate_open.png",
            },
            {
                "id": "plate_later",
                "scene": "sc_field",
                "anchor": True,
                "anchor_reason": "the crowd stands",
                "source_unit_n": 3,
                "stages_phrase": "he looks around",
                "still_path": "out/ch01/stills/plate_later.png",
            },
        ]
    }
    movie = tmp_path / "movie"
    movie.mkdir()
    (movie / "ch01_plates.yaml").write_text(yaml.safe_dump(plates))
    cut = {
        "plates": "movie/ch01_plates.yaml",
        "shots": [
            {"plate_id": "plate_open", "at_offset_seconds": 0, "hold_seconds": 4},
            {"plate_id": "plate_later", "at_offset_seconds": 4, "hold_seconds": 4},
        ],
    }
    (movie / "cut.yaml").write_text(yaml.safe_dump(cut))
    master = {"segments": [{"cut": "movie/cut.yaml"}]}
    (movie / "master.yaml").write_text(yaml.safe_dump(master))
    written = watch_chapter.build(movie / "master.yaml")
    place = [p for p in written if p.parent.name != "pairs"]
    pairs = [p for p in written if p.parent.name == "pairs"]
    assert len(place) == 1
    assert len(pairs) == 1
    sheet = Image.open(place[0])
    assert sheet.width > 80
    manifest = yaml.safe_load((place[0].parent / "manifest.yaml").read_text())
    assert manifest["sheets"][0]["place"] == "plate_open"
    assert manifest["sheets"][0]["shots"][0]["plate_id"] == "plate_later"
    assert manifest["sheets"][0]["shots"][0]["t"] == "0:04"
    assert manifest["pairs"][0]["prev"] == "plate_open"
    assert manifest["pairs"][0]["curr"] == "plate_later"
    pair = Image.open(pairs[0])
    left = pair.getpixel((30, 30))
    right = pair.getpixel((pair.width - 30, 30))
    assert left[1] > left[0]
    assert right[0] > right[1]


def test_pairs_follow_play_order_across_a_scene_change(tmp_path, monkeypatch):
    monkeypatch.setattr(watch_chapter, "ROOT", tmp_path)
    stills = tmp_path / "out/ch01/stills"
    stills.mkdir(parents=True)
    for name, color in (
        ("plate_a.png", (10, 10, 10)),
        ("plate_b.png", (20, 20, 20)),
        ("plate_c.png", (30, 30, 30)),
    ):
        Image.new("RGB", (40, 20), color).save(stills / name)
    plates = {
        "plates": [
            {"id": "plate_a", "scene": "sc_street", "still_path": "out/ch01/stills/plate_a.png"},
            {"id": "plate_b", "scene": "sc_street", "still_path": "out/ch01/stills/plate_b.png"},
            {"id": "plate_c", "scene": "sc_room", "still_path": "out/ch01/stills/plate_c.png"},
        ]
    }
    movie = tmp_path / "movie"
    movie.mkdir()
    (movie / "ch01_plates.yaml").write_text(yaml.safe_dump(plates))
    cut = {
        "plates": "movie/ch01_plates.yaml",
        "shots": [
            {"plate_id": "plate_a", "at_offset_seconds": 0, "hold_seconds": 4},
            {"plate_id": "plate_b", "at_offset_seconds": 4, "hold_seconds": 4},
            {"plate_id": "plate_c", "at_offset_seconds": 8, "hold_seconds": 4},
        ],
    }
    (movie / "cut.yaml").write_text(yaml.safe_dump(cut))
    (movie / "master.yaml").write_text(
        yaml.safe_dump({"segments": [{"cut": "movie/cut.yaml"}]})
    )
    watch_chapter.build(movie / "master.yaml")
    manifest = yaml.safe_load((stills.parent / "watch" / "manifest.yaml").read_text())
    assert [(p["prev"], p["curr"]) for p in manifest["pairs"]] == [
        ("plate_a", "plate_b"),
        ("plate_b", "plate_c"),
    ]
    assert manifest["pairs"][1]["prev_scene"] == "sc_street"
    assert manifest["pairs"][1]["curr_scene"] == "sc_room"


def test_frame_schedule_samples_the_cut_and_the_hold():
    shots = [
        {"t": 0.0, "plate_id": "plate_a", "hold": 4},
        {"t": 4.0, "plate_id": "plate_b", "hold": 4},
    ]
    frames = watch_chapter.frame_schedule(shots, 3)
    assert [f["t"] for f in frames] == [0.0, 3.0, 4.0, 7.0]
    assert [f["id"] for f in frames] == ["f0001", "f0002", "f0003", "f0004"]
    assert frames[0]["plate_id"] == "plate_a"
    assert frames[2]["plate_id"] == "plate_b"
