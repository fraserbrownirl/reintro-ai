"""The contracts two stages share, tested without media.

Each of these encodes a defect that shipped once: a cropped head, a derivation
that re-invented the room, a picture cut off the words it quotes, a staged
phrase that was a paraphrase. A gate is only worth its FAIL if the contract
underneath it holds, so this is where a contributor proves a rule change.
"""

from __future__ import annotations

import pytest

import cut_timing
import derivation
import framing
import scenery


# --- framing (F1–F3): the courier's head ------------------------------------


def test_delivered_aspect_is_not_assumed():
    """3:2 is what the generator returns whatever aspect the prompt asked for."""
    solved = framing.solve_framing(1536, 1024, [])
    assert solved["crop_w"] == pytest.approx(1536)
    assert solved["crop_h"] == pytest.approx(1536 / framing.CANVAS_AR, abs=1)
    assert solved["crop_h"] < 1024, "a 3:2 delivery must lose height to reach 16:9"


def test_face_near_the_top_edge_costs_motion_budget():
    tight = framing.solve_framing(1536, 1024, [(700, 190, 150, 150)])
    roomy = framing.solve_framing(1536, 1024, [(700, 460, 150, 150)])
    assert tight["max_zoom"] <= roomy["max_zoom"]
    assert tight["max_zoom"] <= framing.MAX_ZOOM


def test_composition_no_crop_can_save_is_refused():
    """The plate is regenerated, not silently cropped through a face (F2)."""
    top_and_bottom = [(700, 10, 150, 150), (700, 860, 150, 150)]
    solved = framing.solve_framing(1536, 1024, top_and_bottom)
    assert solved["ok"] is False and solved["reason"]


def test_sixteen_by_nine_close_up_is_shown_full_frame():
    """Nothing is left to crop. Withhold the push instead of refusing the plate."""
    solved = framing.solve_framing(1280, 720, [(675, 12, 504, 542)])
    assert solved["ok"] is True
    assert solved["max_zoom"] == 1.0
    assert solved["pan_x"] == 0.0 and solved["pan_y"] == 0.0


def test_face_cut_by_the_frame_is_refused():
    """A detector box flush with the frame means the head was not delivered."""
    solved = framing.solve_framing(1280, 720, [(400, 0, 220, 200)])
    assert solved["ok"] is False and solved["reason"]


def test_background_extra_does_not_veto_the_hero():
    """Crowd texture is not a staged subject, or the detector edits the film."""
    hero = (700, 400, 300, 300)
    extra = (100, 20, 18, 18)
    staged, _ = framing.staged_faces(1024, [hero, extra])
    assert hero in staged and extra not in staged


# --- derivation (P2): angles off an anchor, not new rolls of the text -------


def test_operator_vocabulary_is_closed_and_declares_its_size():
    assert derivation.OPERATORS, "an empty vocabulary would make any prompt legal"
    for name, spec in derivation.OPERATORS.items():
        assert spec["size"], name
        assert spec["faces"] in ("none", "bigger", "smaller", "any"), name
        assert spec["tolerance"] in derivation.TOLERANCE, name
        assert spec["brief"].strip(), name


def test_closer_must_actually_get_closer():
    assert derivation.face_verdict("closer", 0.20, 0.21), "no push is not `closer`"
    assert derivation.face_verdict("closer", 0.20, 0.40) is None


def test_closer_on_a_prop_is_not_failed_by_a_bystander():
    """A poster that fills the frame is a closer of the poster."""
    assert (
        derivation.face_verdict(
            "closer", 0.0, 0.08, subject="the harbor poster"
        )
        is None
    )
    assert derivation.face_verdict(
        "closer", 0.0, 0.08, subject="the children at the fountain"
    )
    assert derivation.face_verdict(
        "closer", 0.0, 0.08, subject="Gladias at the poster"
    )
    assert "tenth" in derivation.OPERATORS["closer"]["brief"]


def test_a_park_photograph_is_the_place():
    import build_plates

    _framing, brief, nxt = build_plates.description_framing(
        "The second was of a major park, taken from in front of an entrance gate.",
        1,
    )
    assert "unpeopled" in brief
    assert nxt == 1
    prompt = build_plates.make_prompt("a poster", "Close-up", "writing", brief)
    assert "should not exist" not in prompt
    assert "centre-cropped" not in prompt
    assert "words in this instruction" not in prompt.lower()
    assert "generous headroom" in prompt


def test_closer_onto_nobody_is_an_insert():
    assert "insert" in derivation.face_verdict("closer", 0.20, 0.0)


def test_rear_view_closer_is_not_judged_by_a_face_the_anchor_also_lacks():
    """People walking away have no detectable face in either frame."""
    assert derivation.face_verdict("closer", 0.0, 0.0) is None


def test_empty_means_unpeopled():
    assert derivation.face_verdict("empty", 0.0, 0.15)
    assert derivation.face_verdict("empty", 0.0, 0.0) is None


def test_day_for_night_is_caught_as_illumination_drift():
    measured = {"hist_corr": 0.9, "luma_ratio": 0.25, "hue_delta": 2.0, "saturation": 90.0}
    assert "illumination" in derivation.drift_verdict("reverse", measured)


def test_matching_palette_is_not_a_new_light_source():
    """Mean hue moves when a coloured object enters; the palette match is enough."""
    same_place = {
        "hist_corr": 0.85, "luma_ratio": 1.0, "hue_delta": 60.0, "saturation": 40.0,
    }
    assert derivation.drift_verdict("reverse", same_place) is None
    other_grade = {
        "hist_corr": 0.40, "luma_ratio": 1.0, "hue_delta": 60.0, "saturation": 40.0,
    }
    assert "colour of the light" in derivation.drift_verdict("reverse", other_grade)


def test_a_close_subject_fills_the_frame_so_its_hue_is_the_object():
    """Hands and inserts are the object's colour. The same numbers on a place move still fail."""
    filled = {
        "hist_corr": 0.32, "luma_ratio": 0.85, "hue_delta": 145.0, "saturation": 40.0,
    }
    assert derivation.drift_verdict("hands", filled) is None
    assert derivation.drift_verdict("insert", filled) is None
    assert "colour of the light" in derivation.drift_verdict("reverse", filled)
    night = {
        "hist_corr": 0.90, "luma_ratio": 0.25, "hue_delta": 2.0, "saturation": 90.0,
    }
    assert "illumination" in derivation.drift_verdict("hands", night)


def test_foreground_shoulder_and_a_filled_depth_are_not_a_new_light():
    """An over-the-shoulder darkens the average. A depth onto a tree fills the frame with leaves."""
    shoulder = {
        "hist_corr": 0.80, "luma_ratio": 0.69, "hue_delta": 55.0, "saturation": 40.0,
    }
    assert derivation.drift_verdict("ots", shoulder) is None
    canopy = {
        "hist_corr": 0.58, "luma_ratio": 0.95, "hue_delta": 50.0, "saturation": 40.0,
    }
    assert derivation.drift_verdict("depth", canopy) is None
    assert "colour of the light" in derivation.drift_verdict("reverse", canopy)
    night = {
        "hist_corr": 0.90, "luma_ratio": 0.25, "hue_delta": 2.0, "saturation": 90.0,
    }
    assert "illumination" in derivation.drift_verdict("ots", night)


def test_reverse_onto_the_other_wall_is_not_a_new_light():
    """The opposite wall changes which colour is large. The light does not change."""
    wall = {
        "hist_corr": 0.61, "luma_ratio": 1.01, "hue_delta": 29.0, "saturation": 59.0,
    }
    assert derivation.drift_verdict("reverse", wall) is None
    assert "colour of the light" in derivation.drift_verdict("orbit", wall)


def test_hue_verdicts_are_not_issued_on_near_grey_frames():
    """Circular mean hue is noise below the saturation floor."""
    grey = {"hist_corr": 0.95, "luma_ratio": 1.0, "hue_delta": 180.0, "saturation": 1.0}
    assert derivation.drift_verdict("reverse", grey) is None


LOCK = {
    "id": "sc_1",
    "units": [1, 4],
    "place": "hotel bar",
    "interior_exterior": "interior",
    "layout": "long counter along the left wall, stools, tables beyond",
    "light": "low amber from behind the bottles",
    "time_of_day": "late evening",
    "cast": ["manfred"],
    "props": ["a glass of beer on the counter"],
    "palette": "amber and brown",
    "invented": ["stool upholstery"],
}


def test_derivation_prompt_does_not_illustrate_the_lock_prose():
    """The reference photograph is the place. Pasting the layout makes the model repaint it."""
    prompt = derivation.prompt_for("depth", LOCK, "He waits in the hotel bar.", "the bottles")
    assert "long counter" not in prompt
    assert "Light:" in prompt
    assert "Place: hotel bar." in prompt
    # The prop list and the cast are the scene's whole inventory. Pasting
    # them paints a later object, or a person who has not entered, into this shot.
    assert "Props:" not in prompt
    assert "Cast:" not in prompt
    assert "a glass of beer" not in prompt


def test_derivation_prompt_does_not_paint_the_place_inventory():
    """Later sentences of the place card are the sign list. The photograph is the street."""
    lock = dict(LOCK)
    lock["place"] = "hotel bar. Signs with colored blinking lights for sensors."
    prompt = derivation.prompt_for("wider", lock, "He waits in the hotel bar.", "the bottles")
    assert "Place: hotel bar." in prompt
    assert "blinking" not in prompt
    assert "sensors" not in prompt


def test_derivation_prompt_holds_continuity_fields_when_the_lock_has_them():
    lock = dict(LOCK)
    lock["wardrobe"] = "a blue coat"
    lock["direction"] = "walking toward frame left"
    prompt = derivation.prompt_for("closer", lock, "He waits in the hotel bar.", "manfred")
    assert "Wardrobe: a blue coat." in prompt
    assert "Direction: walking toward frame left." in prompt
    assert "long counter" not in prompt


def test_prompt_scaffold_words_are_not_read_as_scene_content():
    """Otherwise the prompt's own craft language passes the foreign-noun check."""
    vocabulary = derivation.scene_vocabulary(LOCK, ["He waits in the hotel bar."])
    prompt = derivation.prompt_for("wider", LOCK, "He waits in the hotel bar.")
    assert derivation.foreign_nouns(prompt, vocabulary) == []


def test_object_absent_from_the_scene_is_flagged():
    vocabulary = derivation.scene_vocabulary(LOCK, ["He waits in the hotel bar."])
    invented = derivation.prompt_for("wider", LOCK, "") + " a helicopter overhead"
    assert "helicopter" in derivation.foreign_nouns(invented, vocabulary)


# --- scenery harvest (P3/P5): judged, not pattern-matched -------------------


def test_staged_phrase_must_be_quoted_not_paraphrased():
    text = "The robotized warehouse next door is busy packing pallets."
    assert scenery.phrase_is_literal(text, "robotized warehouse next door")
    assert not scenery.phrase_is_literal(text, "a busy automated warehouse")


def test_figurative_phrase_needs_a_defense_or_no_picture():
    units = [{"bucket": "narration", "text": "The market abstraction thickens around him."}]
    record = {
        "n": 1,
        "stages_phrase": "The market abstraction thickens around him",
        "scene": "sc_1",
        "why": "the line names the pressure in the room",
        "tests": {t: "answered" for t in scenery.TESTS},
    }
    assert any("figurative" in d for d in scenery.record_defects(record, units))
    record["figurative_defense"] = "in frame: trading screens, tickers, crowded desks"
    assert scenery.record_defects(record, units) == []


def test_unanswered_stageability_tests_are_not_a_judgment():
    units = [{"bucket": "narration", "text": "Rain sheets across the empty loading yard."}]
    record = {
        "n": 1,
        "stages_phrase": "Rain sheets across the empty loading yard",
        "scene": "sc_1",
        "why": "the yard is the picture the line describes",
        "tests": {},
    }
    assert any("stageability test" in d for d in scenery.record_defects(record, units))


def test_description_units_are_not_scenery_harvest():
    units = [{"bucket": "description", "text": "Rain sheets across the empty yard."}]
    record = {
        "n": 1,
        "stages_phrase": "Rain sheets across the empty yard",
        "scene": "sc_1",
        "why": "x",
        "tests": {t: "answered" for t in scenery.TESTS},
    }
    assert any("SPOKEN" in d for d in scenery.record_defects(record, units))


# --- phrase timing (P11): the picture lands on the words --------------------


def test_staging_source_distance_uses_serves_spoken():
    plate = {"source_unit_n": 113, "serves_spoken": 154}
    assert cut_timing.plate_staging_unit(plate) == 154
    assert cut_timing.staging_source_distance(plate, 152, 156) == 0
    assert cut_timing.staging_source_distance(plate, 140, 145) > 0
    noted = {"source_unit_n": 2, "serves_spoken": "S39 he checks the watch"}
    assert cut_timing.plate_staging_unit(noted) == 39


def test_phrase_window_tracks_position_inside_the_sentence():
    text = "He crosses the concourse. " * 4 + "Then the tram bell rings."
    entry = {"start": 0.0, "audio_start": 0.0, "seconds": 10.0, "pre_roll": 0.0, "pad": 0.0}
    early = cut_timing.phrase_window(entry, text, "He crosses the concourse")
    late = cut_timing.phrase_window(entry, text, "the tram bell rings")
    assert early["start"] < 1.0
    assert late["start"] > early["start"] + cut_timing.PHRASE_WINDOW_TOLERANCE


def test_pickup_silence_does_not_drag_the_estimate_off_the_words():
    text = "Then the tram bell rings."
    entry = {"start": 0.0, "audio_start": 2.0, "seconds": 6.0, "pre_roll": 2.0, "pad": 0.0}
    window = cut_timing.phrase_window(entry, text, "tram bell rings")
    assert window["start"] >= 2.0, "speech starts after the D9 pre-roll"


def test_phrase_absent_from_the_text_has_no_window():
    entry = {"start": 0.0, "audio_start": 0.0, "seconds": 4.0}
    assert cut_timing.phrase_window(entry, "A quiet room.", "a helicopter") is None


# --- unpictured speech holds the scene (D4) ---------------------------------


def _line(text="A spoken line with nothing to photograph here at all."):
    return {"bucket": "narration", "text": text}


def test_unpictured_lines_may_hold_a_same_scene_picture():
    import validate_cut

    units = [_line() for _ in range(12)]
    plate = {
        "source_unit_n": 2,
        "inventory_kind": "narration_scenery",
        "stages_phrase": "nothing to photograph",
    }
    shot = {"from_spoken": 8, "through_spoken": 10, "start": 30.0, "end": 38.0}
    pictured = validate_cut.pictured_units({"plate_S2_1": plate})
    assert validate_cut.unpictured_continuation(shot, plate, units, pictured, 1, 12)


def test_a_hold_does_not_replace_the_shot_on_the_phrase():
    import validate_cut

    text = "He walks the whole length of the hall before the lamp is lit at the far end."
    units = [_line(text if n == 2 else "Nothing visible is named in this stretch of talk.") for n in range(1, 13)]
    plate = {
        "id": "plate_S2_1",
        "source_unit_n": 2,
        "inventory_kind": "narration_scenery",
        "stages_phrase": "the lamp is lit",
    }
    # The only shot sits on later silent lines and never reaches the lamp.
    shot = {
        "plate_id": "plate_S2_1",
        "from_spoken": 8,
        "through_spoken": 10,
        "start": 40.0,
        "end": 48.0,
    }
    spine = [{"n": 2, "start": 0.0, "audio_start": 0.0, "seconds": 8.0, "pre_roll": 0.0, "pad": 0.0}]
    missing = validate_cut.pictures_missing_their_words(
        [shot], {"plate_S2_1": plate}, spine, units
    )
    assert any("never lands on its words" in m for m in missing)


def test_covering_another_lines_picture_is_not_a_place_hold():
    import validate_cut

    units = [_line() for _ in range(12)]
    plates = {
        "plate_S2_1": {"source_unit_n": 2, "inventory_kind": "narration_scenery", "stages_phrase": "x"},
        "plate_S9_1": {"source_unit_n": 9, "inventory_kind": "narration_scenery", "stages_phrase": "y"},
    }
    shot = {"from_spoken": 8, "through_spoken": 10}
    pictured = validate_cut.pictured_units(plates)
    assert not validate_cut.unpictured_continuation(
        shot, plates["plate_S2_1"], units, pictured, 1, 12
    )


def test_dissolve_chain_keeps_the_narration_breath():
    """The last shot used to be rendered without the fade extension, so the
    picture ran one fade short of the voice and the mux cut the sentence
    pause off the end of every segment."""
    import assemble_segment_animatic as asm

    holds = [4.0, 5.5, 3.2, 6.0]
    assert asm.xfade_output_seconds(holds) == pytest.approx(sum(holds))
    assert asm.clip_render_seconds(4.0, 1) == pytest.approx(4.0)
    assert asm.clip_render_seconds(4.0, len(holds)) == pytest.approx(4.0 + asm.FADE)


def test_a_description_picture_may_take_the_silence_before_the_next_sentence():
    import validate_cut

    units = [
        {"bucket": "narration", "text": "The houses."},
        {"bucket": "description", "text": "Thick green shrubbery."},
        {"bucket": "narration", "text": "The path became a bridge."},
    ]
    plate = {"source_unit_n": 2, "stages_phrase": "Thick green shrubbery."}
    pickup = {
        "plate_id": "shrub",
        "from_spoken": 3,
        "through_spoken": 3,
        "at_offset_seconds": 0.0,
        "hold_seconds": 2.5,
        "pre_roll_seconds": 2.5,
        "why": "the shrubbery, before the bridge is spoken",
    }
    over_the_words = dict(pickup, hold_seconds=6.0)
    plates = {
        "shrub": plate,
        "bridge": {"source_unit_n": 3, "stages_phrase": "The path became a bridge."},
    }
    errors, _ = validate_cut.advisory_d12_and_captions(
        [pickup], plates, units, 1, 3
    )
    assert errors == []
    errors, _ = validate_cut.advisory_d12_and_captions(
        [over_the_words], plates, units, 1, 3
    )
    assert any("not the words" in e for e in errors)


def test_a_plate_from_another_scene_cannot_hold_the_lecture():
    import validate_cut

    units = [_line() for _ in range(12)]
    plate = {"source_unit_n": 2, "inventory_kind": "narration_scenery", "stages_phrase": "x"}
    shot = {"from_spoken": 8, "through_spoken": 10}
    pictured = validate_cut.pictured_units({"plate_S2_1": plate})
    assert not validate_cut.unpictured_continuation(shot, plate, units, pictured, 6, 12)
