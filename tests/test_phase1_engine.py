"""Phase 1 engine tests: work-rooted on-stage refs, positive prompts, D5/P2, packer.

All fixtures live under tmp_path; no real chapter outputs are touched.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from PIL import Image

import build_plates
import derivation
import plate_character_refs as pcr
import seat_on_words as sow
import validate_cut
import validate_plate_provenance as vpp


def _make_png(path: Path, color: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 36), color).save(path)


def _make_workbook(tmp_path: Path, work_id: str = "book", chars: tuple[str, ...] = ("gladias", "mov")) -> Path:
    work_root = tmp_path / "works" / work_id
    work_root.mkdir(parents=True, exist_ok=True)
    (work_root / "work.yaml").write_text(
        yaml.safe_dump({"id": work_id, "title": "Book", "chapters": {1: {"source": "source/ch1.txt"}}})
    )
    for idx, ch in enumerate(chars):
        _make_png(work_root / "refs" / ch / "canonical.png", (40 + idx * 30, 50, 120))
    return work_root


# --- 1. Work-rooted, on-stage character reference resolver ------------------


def test_derivation_in_workbook_preserves_character_canonical(tmp_path: Path):
    """Exact plate_S4_1 failure: Gladias canonical must survive into derivations."""
    work_root = _make_workbook(tmp_path, "snowbook", ("gladias",))
    anchor_still = work_root / "out" / "ch01" / "stills" / "plate_S2_1.png"
    _make_png(anchor_still, (120, 120, 130))

    locks_path = work_root / "movie" / "ch01_scene_locks.yaml"
    locks_path.parent.mkdir(parents=True, exist_ok=True)
    locks_path.write_text(
        yaml.safe_dump(
            {
                "scenes": [
                    {
                        "id": "sc_sidewalk",
                        "units": [1, 4],
                        "place": "A sidewalk in Meldan lined with small shops. He crosses a street.",
                        "interior_exterior": "exterior",
                        "layout": "Gladias alone on the sidewalk, then the crossing.",
                        "light": "Overcast daylight. No sun, sky, or weather is described.",
                        "time_of_day": "daytime",
                        "cast": ["gladias"],
                        "props": [{"name": "shops", "state": "open along both sides"}],
                        "palette": "Muted stone and shopfront glass. No paint color, sky color, or robe color is restated here.",
                        "invented": ["Sky and clock hour."],
                    }
                ]
            }
        )
    )
    plates_path = work_root / "movie" / "ch01_plates.yaml"
    plates_path.write_text(
        yaml.safe_dump(
            {
                "package_id": "ch01_plates",
                "character_ref_root": "works/snowbook/refs/",
                "plates": [
                    {
                        "id": "plate_S2_1",
                        "source_unit_n": 2,
                        "source_unit_id": "ch01_u0002",
                        "bucket": "narration",
                        "scene": "sc_sidewalk",
                        "anchor": True,
                        "stages_phrase": "Gladias was walking forward along a sidewalk.",
                        "description_text": "Gladias was walking forward along a sidewalk.",
                        "still_path": "works/snowbook/out/ch01/stills/plate_S2_1.png",
                        "reference_images": ["works/snowbook/refs/gladias/canonical.png"],
                    }
                ],
            }
        )
    )
    plan_path = work_root / "movie" / "ch01_plan.yaml"
    plan_path.write_text(
        yaml.safe_dump(
            {
                "scenes": [
                    {
                        "scene": "sc_sidewalk",
                        "anchor": "plate_S2_1",
                        "derivations": [
                            {"operator": "wider", "subject": "the sidewalk", "beat": 4},
                            {"operator": "empty", "subject": "the sidewalk", "beat": 4},
                        ],
                    }
                ]
            }
        )
    )

    rc = build_plates.derive_mode(
        plan_path, plates_path, locks_path, work_root=work_root, repo=tmp_path
    )
    assert rc == 0
    out_plates = yaml.safe_load(plates_path.read_text())["plates"]
    wider = next(p for p in out_plates if p.get("derivation") == "wider")
    empty = next(p for p in out_plates if p.get("derivation") == "empty")

    assert wider["reference_images"] == [
        "works/snowbook/out/ch01/stills/plate_S2_1.png",
        "works/snowbook/refs/gladias/canonical.png",
    ]
    assert "Match Gladias's appearance and wardrobe to Gladias's reference image." in wider["prompt"]
    assert empty["reference_images"] == ["works/snowbook/out/ch01/stills/plate_S2_1.png"]
    assert derivation.prompt_poison_matches(wider["prompt"]) == []
    assert "No sun, sky" not in wider["prompt"]
    assert "No paint color" not in wider["prompt"]
    assert "centre-cropped" not in wider["prompt"]


def test_late_arrival_not_attached_before_entrance_unit(tmp_path: Path):
    """Mov enters at unit 42 in sc_tunnel; unit 5 pronoun must keep Gladias only."""
    work_root = _make_workbook(tmp_path, "snowbook", ("gladias", "mov"))
    lock = {
        "id": "sc_tunnel",
        "units": [5, 69],
        "place": "A concrete tunnel sloping down from the street.",
        "layout": "Gladias stops at the poster. Mov comes up behind him and joins him.",
        "cast": ["gladias", "mov"],
    }
    units = [{"bucket": "narration", "text": "Silent step."} for _ in range(69)]
    units[1] = {"bucket": "narration", "text": "Gladias was walking forward along a sidewalk."}
    units[4] = {"bucket": "narration", "text": "He stepped down into the dim tunnel."}
    units[41] = {"bucket": "narration", "text": "Mov came up behind him beside the poster."}

    # At unit 5, pronoun resolves to Gladias (already on stage), NEVER Mov.
    refs_5, stage_5 = pcr.resolve_refs_for_beat(
        "He stepped down into the dim tunnel.",
        work_root=work_root,
        repo=tmp_path,
        lock=lock,
        unit_n=5,
        units=units,
        prior_stage=["gladias"],
    )
    assert stage_5 == ["gladias"]
    assert refs_5 == ["works/snowbook/refs/gladias/canonical.png"]

    # At unit 5, an unpeopled shot gets no character refs at all.
    refs_empty, stage_empty = pcr.resolve_refs_for_beat(
        "the road sloped down into a tunnel",
        work_root=work_root,
        repo=tmp_path,
        lock=lock,
        unit_n=5,
        units=units,
        prior_stage=["gladias"],
        unpeopled=True,
    )
    assert stage_empty == []
    assert refs_empty == []

    # At unit 42, Mov is named and his canonical enters.
    refs_42, stage_42 = pcr.resolve_refs_for_beat(
        "Mov came up behind him beside the poster.",
        work_root=work_root,
        repo=tmp_path,
        lock=lock,
        unit_n=42,
        units=units,
        prior_stage=["gladias"],
    )
    assert stage_42 == ["mov"]
    assert refs_42 == ["works/snowbook/refs/mov/canonical.png"]


def test_dynamic_discovery_works_for_arbitrary_workbook_cast(tmp_path: Path):
    """No hardcoded NAMED_REF_CHARS / REF_MAP: brand-new character name works."""
    work_root = _make_workbook(tmp_path, "otherbook", ("kestrel",))
    refs, names = pcr.resolve_refs_for_beat(
        "Kestrel leaned over the railing.",
        work_root=work_root,
        repo=tmp_path,
    )
    assert names == ["kestrel"]
    assert refs == ["works/otherbook/refs/kestrel/canonical.png"]

    # Provenance gate discovers Kestrel under works/otherbook/refs/ automatically.
    still = work_root / "out" / "ch01" / "stills" / "plate_S1_1.png"
    _make_png(still, (90, 100, 110))
    plates_path = work_root / "movie" / "ch01_plates.yaml"
    plates_path.parent.mkdir(parents=True, exist_ok=True)
    plates = [
        {
            "id": "plate_S1_1",
            "source_unit_n": 1,
            "source_unit_id": "ch01_u0001",
            "stages_phrase": "Kestrel leaned over the railing.",
            "still_path": "works/otherbook/out/ch01/stills/plate_S1_1.png",
            "reference_images": [],
        }
    ]
    errors, _ = vpp.check_plates(
        plates,
        1,
        artifact_root=work_root,
        repo=tmp_path,
        package={"character_ref_root": "works/otherbook/refs/"},
        plates_path=plates_path,
    )
    assert any("kestrel" in e for e in errors)


# --- 2. Positive-only prompt compiler ---------------------------------------


def test_scenery_prompt_strips_absences_governance_and_future_events():
    lock = {
        "id": "sc_tunnel",
        "units": [5, 69],
        "place": (
            "The far side of the street slopes down and becomes a concrete tunnel. "
            "A Y-shaped intersection. Mov meets him there."
        ),
        "interior_exterior": "interior",
        "layout": "Gladias at the poster. Mov comes up behind him and opens a package.",
        "light": "Dim overhead strip light. No lamp color is named.",
        "time_of_day": "daytime",
        "cast": ["gladias", "mov"],
        "props": [{"name": "poster", "state": "taped at four corners"}],
        "palette": "Cool grey concrete. No wall color is named. Not a color chosen for this tunnel.",
        "invented": ["Tunnel wall material and color."],
    }
    prompt = derivation.scenery_prompt(
        "Wide establishing shot, grounded location light",
        "subjects small; environment dominates",
        "the road sloped down, and transitioned seamlessly into a tunnel",
        lock,
        char_names=["gladias"],
    )
    assert derivation.prompt_poison_matches(prompt) == []
    assert "No lamp color" not in prompt
    assert "No wall color" not in prompt
    assert "should not exist" not in prompt
    assert "centre-cropped" not in prompt
    assert "Mov" not in prompt
    assert "Y-shaped" not in prompt
    assert "Match Gladias's appearance and wardrobe to Gladias's reference image." in prompt


def test_canonical_reference_overrides_lock_wardrobe_on_derivation():
    lock = {
        "id": "sc_harbor",
        "units": [150, 156],
        "place": "A sunlit harbor plaza.",
        "interior_exterior": "exterior",
        "layout": "Harbor plaza and stone quay.",
        "light": "Bright afternoon sunlight",
        "time_of_day": "daytime",
        "cast": ["gladias"],
        "props": [],
        "palette": "Pale stone and blue water",
        "wardrobe": "a dark wool coat and purple scarf",
        "invented": [],
    }
    prompt = derivation.prompt_for(
        "wider", lock, "He walked onto the plaza.", "the plaza", char_names=["gladias"]
    )
    assert "Wardrobe:" not in prompt
    assert "Match Gladias's appearance and wardrobe to Gladias's reference image." in prompt


# --- 3. Finished seat_on_words packer ---------------------------------------


def _synthetic_spine(units: list[dict], pre_rolls: dict[int, float]) -> list[dict]:
    t = 0.0
    spine = []
    for n, u in enumerate(units, 1):
        if u["bucket"] not in ("narration", "dialog"):
            continue
        pre = float(pre_rolls.get(n) or 0.0)
        start = round(t, 3)
        audio_start = round(t + pre, 3)
        end = round(audio_start + float(u["seconds"]), 3)
        spine.append(
            {
                "n": n,
                "start": start,
                "audio_start": audio_start,
                "end": end,
                "seconds": float(u["seconds"]),
                "pre_roll": pre,
                "pad": 0.0,
            }
        )
        t = end
    return spine


def test_packer_closes_concert_style_multi_second_hole():
    """Reproduces ch01's 5–7s remainder at the 12s cap and proves clean closure."""
    units = [
        {"bucket": "narration", "text": "The hall stretches ahead.", "seconds": 10.0},
        {"bucket": "narration", "text": "Long quiet exposition continues.", "seconds": 7.0},
        {"bucket": "narration", "text": "A single lamp glows at the far end.", "seconds": 5.0},
        {"bucket": "narration", "text": "The doorway shuts behind them.", "seconds": 5.0},
    ]
    plates = {
        "p1": {"id": "p1", "source_unit_n": 1, "serves_spoken": 1, "stages_phrase": "The hall stretches ahead", "inventory_kind": "narration_scenery"},
        "p3": {"id": "p3", "source_unit_n": 3, "serves_spoken": 3, "stages_phrase": "A single lamp glows", "inventory_kind": "narration_scenery"},
        "p4": {"id": "p4", "source_unit_n": 4, "serves_spoken": 4, "stages_phrase": "The doorway shuts", "inventory_kind": "narration_scenery"},
    }
    cut = {
        "package_id": "test",
        "unit_range": [1, 4],
        "shots": [{"plate_id": "p1"}, {"plate_id": "p3"}, {"plate_id": "p4"}],
    }
    spoken = {1, 2, 3, 4}
    pre_rolls, pre_q, main_q, old = sow.plan_queues(cut, plates, units, spoken)
    spine = _synthetic_spine(units, pre_rolls)
    seated = sow.seat_cut(cut, units, spine, pre_rolls, pre_q, main_q, old, plates=plates)

    by_n = {s["n"]: s for s in spine}
    resolved = validate_cut.resolve_shots(seated, spine)
    assert resolved[0]["start"] == pytest.approx(0.0, abs=0.05)
    assert resolved[-1]["end"] == pytest.approx(spine[-1]["end"], abs=0.05)
    for i in range(len(resolved) - 1):
        assert resolved[i + 1]["start"] - resolved[i]["end"] == pytest.approx(0.0, abs=0.05)
    for sh in seated["shots"]:
        assert sh["at_offset_seconds"] >= 0.0
        assert sh["hold_seconds"] <= 12.0 + 0.05
    # Verify p3 still covers its own sentence (unit 3: 17.0..22.0s).
    p3_shot = next(s for s in resolved if s["plate_id"] == "p3")
    assert p3_shot["start"] <= by_n[3]["end"] - 0.5
    assert p3_shot["end"] >= by_n[3]["audio_start"] + 0.5


def test_packer_allows_source_figure_to_hold_poster_essay_span():
    """S9–S32 poster essay: one source_figure covers 45s cleanly without fake angles."""
    units = [
        {"bucket": "narration", "text": "Gladias stopped before the wall.", "seconds": 5.0},
        {"bucket": "narration", "text": "The poster laid out the Arctic charter.", "seconds": 25.0},
        {"bucket": "narration", "text": "Its second clause listed every port.", "seconds": 20.0},
        {"bucket": "narration", "text": "He walked on down the bore.", "seconds": 5.0},
    ]
    plates = {
        "p1": {"id": "p1", "source_unit_n": 1, "serves_spoken": 1, "stages_phrase": "stopped before the wall", "inventory_kind": "narration_scenery"},
        "fig1": {"id": "fig1", "source_unit_n": 2, "serves_spoken": 2, "stages_phrase": "The poster", "inventory_kind": "source_figure"},
        "p4": {"id": "p4", "source_unit_n": 4, "serves_spoken": 4, "stages_phrase": "walked on down the bore", "inventory_kind": "narration_scenery"},
    }
    cut = {
        "package_id": "poster_span",
        "unit_range": [1, 4],
        "shots": [{"plate_id": "p1"}, {"plate_id": "fig1"}, {"plate_id": "p4"}],
    }
    pre_rolls, pre_q, main_q, old = sow.plan_queues(cut, plates, units, {1, 2, 3, 4})
    spine = _synthetic_spine(units, pre_rolls)
    seated = sow.seat_cut(cut, units, spine, pre_rolls, pre_q, main_q, old, plates=plates)
    resolved = validate_cut.resolve_shots(seated, spine)

    fig_shot = next(s for s in resolved if s["plate_id"] == "fig1")
    assert fig_shot["seconds"] == pytest.approx(45.0, abs=0.05)
    assert validate_cut.hold_cap_errors(resolved, plates) == []


def test_packer_fails_closed_with_structured_shortage():
    """35s bed with 2 photo plates (max 24s) fails closed instead of reusing or gapping."""
    units = [
        {"bucket": "narration", "text": "The concrete bore slopes down.", "seconds": 10.0},
        {"bucket": "narration", "text": "Abstract thought continues.", "seconds": 10.0},
        {"bucket": "narration", "text": "More abstract thought continues.", "seconds": 10.0},
        {"bucket": "narration", "text": "Daylight opens ahead.", "seconds": 5.0},
    ]
    plates = {
        "p1": {"id": "p1", "source_unit_n": 1, "serves_spoken": 1, "stages_phrase": "concrete bore", "inventory_kind": "narration_scenery"},
        "p4": {"id": "p4", "source_unit_n": 4, "serves_spoken": 4, "stages_phrase": "Daylight opens", "inventory_kind": "narration_scenery"},
    }
    cut = {
        "package_id": "short_bed",
        "unit_range": [1, 4],
        "shots": [{"plate_id": "p1"}, {"plate_id": "p4"}],
    }
    pre_rolls, pre_q, main_q, old = sow.plan_queues(cut, plates, units, {1, 2, 3, 4})
    spine = _synthetic_spine(units, pre_rolls)
    with pytest.raises(sow.PackingShortageError) as exc:
        sow.seat_cut(cut, units, spine, pre_rolls, pre_q, main_q, old, plates=plates)
    shortages = exc.value.shortages
    assert len(shortages) == 1
    assert shortages[0]["seconds"] == pytest.approx(11.0, abs=0.1)
    assert 2 in shortages[0]["spoken_units"]
    assert set(shortages[0]["refused_reuse_plates"]) == {"p1", "p4"}


# --- 4. Audit-driven visual & pacing guards ---------------------------------


def test_derivation_prompt_omits_raw_moment_quote_and_forbids_split_screen():
    lock = {
        "id": "sc_elevator",
        "units": [119, 123],
        "place": "A dark stone elevator cab.",
        "interior_exterior": "interior",
        "layout": "Zei enters and puts his watch on the tray.",
        "light": "Soft overhead recessed light",
        "time_of_day": "daytime",
        "cast": ["zei"],
        "props": [{"name": "tray", "state": "open in the wall"}],
        "palette": "Matte charcoal and brushed steel",
        "invented": [],
    }
    prompt = derivation.prompt_for(
        "insert",
        lock,
        "A tray opened up in the wall.",
        "the metal tray inside the elevator wall",
        char_names=["zei"],
    )
    assert 'Moment: "' not in prompt
    assert "A tray opened up" not in prompt
    assert "Single continuous unsplit photograph" in prompt


def test_split_screen_detector_catches_divider_and_passes_continuous_frame():
    import numpy as np
    import framing

    rng = np.random.default_rng(7)
    clean = rng.integers(80, 120, size=(720, 1280, 3), dtype=np.uint8)
    assert framing.split_screen_error(clean) is None

    split = clean.copy()
    # Left half darker studio wall, crisp white 4px vertical divider, right half lighter.
    split[:, :638] = 65
    split[:, 638:642] = 248
    split[:, 642:] = 155
    err = framing.split_screen_error(split)
    assert err is not None
    assert "split-screen" in err


def test_join_silence_errors_tolerates_concat_clock_drift_but_fails_short_pause():
    import validate_tts_pacing as vtp

    # True 0.59s silence shifted by +0.06s due to multi-segment AAC concat priming.
    silences_ok = [(10.06, 10.65)]
    assert vtp.join_silence_errors([(10.0, "S272")], silences_ok, clock_drift=0.10) == []
    # Truncated 0.30s silence must STILL fail even with clock_drift.
    silences_short = [(10.06, 10.36)]
    errs = vtp.join_silence_errors([(10.0, "S272")], silences_short, clock_drift=0.10)
    assert len(errs) == 1
    assert "S272" in errs[0]


def test_render_html_preserves_svg_text_proportions():
    import source_figures as sf

    html = sf.render_html('<div class="device-view"><svg viewBox="0 0 318 307"><text font-size="12">dze</text></svg></div>', "")
    assert "font-size: 22px !important" not in html
    assert "tr.height < 18" in html
