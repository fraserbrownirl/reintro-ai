"""Source screens are found in the page, then seated once."""

from __future__ import annotations

from source_figures import assign_units, extract_figures, seat_cut

PAGE = """
<div class="document-page">
<nav class="chapter-nav"><svg><text>next</text></svg></nav>
<p>He looked down.</p>
<div class="device-view"><table><tr><td>Vote on: Somewhere</td></tr></table></div>
<p>He thought about it.</p>
<div class="device-view"><p>Same card</p></div>
<svg><text>Score 92</text></svg>
</div>
"""


def test_extract_finds_screens_and_skips_nav():
    figures = extract_figures(PAGE)
    kinds = [f["kind"] for f in figures]
    assert kinds == ["device-view", "device-view", "svg"]
    assert figures[0]["plate_id"] == "source_fig_01"
    assert "Vote on: Somewhere" in figures[0]["text"]
    assert "next" not in figures[0]["text"]
    assert "Score 92" in figures[2]["text"]


def test_identical_runs_stay_with_their_own_screen():
    figures = [
        {"text": "Vote on: Somewhere"},
        {"text": "Vote on: Somewhere"},
    ]
    units = [
        {"bucket": "narration", "text": "He looked down."},
        {"bucket": "description", "text": "Vote on: Somewhere"},
        {"bucket": "narration", "text": "He thought about it."},
        {"bucket": "description", "text": "Vote on: Somewhere"},
    ]
    assign_units(figures, units)
    assert figures[0]["units"] == [2]
    assert figures[1]["units"] == [4]


def test_a_screen_with_no_description_line_does_not_eat_the_next():
    figures = [
        {"text": "A poster essay that never appears as its own sentence."},
        {"text": "From Message Time Seila"},
    ]
    units = [
        {"bucket": "narration", "text": "His watch buzzed."},
        {"bucket": "description", "text": "From | Message | Time"},
        {"bucket": "description", "text": "Time Seila"},
    ]
    assign_units(figures, units)
    assert figures[0]["units"] == []
    assert figures[1]["units"] == [2, 3]


def test_seat_shows_the_screen_once_and_keeps_the_clock():
    figures = [
        {
            "plate_id": "source_fig_01",
            "text": "Vote on: Somewhere",
            "units": [2, 3],
            "source_unit_n": 2,
            "unit_texts": ["vote on: somewhere"],
        }
    ]
    plates = {
        "plate_look": {
            "id": "plate_look",
            "source_unit_n": 2,
            "inventory_kind": "narration_scenery",
        },
        "plate_again": {
            "id": "plate_again",
            "source_unit_n": 3,
            "inventory_kind": "narration_scenery",
        },
        "source_fig_01": {"id": "source_fig_01", "inventory_kind": "source_figure"},
    }
    cut = {
        "unit_range": [1, 4],
        "shots": [
            {"plate_id": "plate_look", "from_spoken": 1, "through_spoken": 1,
             "at_offset_seconds": 0.0, "hold_seconds": 2.0, "why": "the street"},
            {"plate_id": "plate_again", "from_spoken": 1, "through_spoken": 1,
             "at_offset_seconds": 2.0, "hold_seconds": 1.5, "why": "Vote on: Somewhere"},
        ],
    }
    assert seat_cut(cut, plates, figures)
    assert [sh["plate_id"] for sh in cut["shots"]] == ["source_fig_01", "plate_again"]
    assert [sh["hold_seconds"] for sh in cut["shots"]] == [2.0, 1.5]


def test_legibility_scores_the_words_not_the_margin(tmp_path):
    """A bright page margin is not the type. Faint words fail. Words that
    clear the ink and contrast floors pass, even on a field of one color."""
    from pathlib import Path

    import cv2
    import numpy as np

    from source_figures import still_legibility_errors

    def frame(text_gray: int, scale: float) -> Path:
        img = np.full((720, 1280), 16, np.uint8)
        img[:, :80] = 240  # a bright margin that must not decide the verdict
        cv2.putText(
            img, "Land tax 1.51 percent due",
            (120, 360), cv2.FONT_HERSHEY_SIMPLEX, scale, int(text_gray), 2, cv2.LINE_AA,
        )
        path = tmp_path / f"screen-{text_gray}-{scale}.png"
        cv2.imwrite(str(path), img)
        return path

    faint = still_legibility_errors(frame(40, 0.4))
    assert any("too faint" in e or "too small" in e for e in faint)
    clear = still_legibility_errors(frame(245, 1.4))
    assert clear == []


def test_legibility_handles_mixed_polarity_card(tmp_path):
    """A card with both light-on-dark headers and dark-on-light buttons passes
    because each glyph is measured against its own local surface."""
    import cv2
    import numpy as np

    from source_figures import still_legibility_errors

    img = np.full((720, 1280), 20, np.uint8)
    cv2.putText(
        img, "Please choose your meal!",
        (140, 180), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 248, 3, cv2.LINE_AA,
    )
    img[320:540, 140:1140] = 228
    cv2.putText(
        img, "Noodles Rice Soup Tea Cake",
        (170, 450), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 28, 3, cv2.LINE_AA,
    )
    path = tmp_path / "mixed-polarity.png"
    cv2.imwrite(str(path), img)
    assert still_legibility_errors(path) == []
