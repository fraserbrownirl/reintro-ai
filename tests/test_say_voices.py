"""P12: the catalog seats the voice. The agent only judges the role."""

from say_voices import assignment_errors, parse_say_list, plan


INSTALLED = {
    "Zoe (Premium)",
    "Ava (Premium)",
    "Evan (Enhanced)",
    "Nathan (Enhanced)",
    "Tom (Enhanced)",
    "Noelle (Enhanced)",
    "Junior",
    "Zarvox",
    "Albert",
    "Ralph",
    "Fred",
    "Eddy (English (US))",
    "Kathy",
}


def _cast(voices: dict) -> dict:
    return {"provider": "macos_say", "default_model": "macos_say", "voices": voices}


def _speaker(role: str, voice: str = "", **extra) -> dict:
    entry = {"model": "macos_say", "say_role": role, "say_language": "American"}
    if voice:
        entry["say_voice"] = voice
        entry["voice"] = voice
    entry.update(extra)
    return entry


def test_say_list_keeps_the_parenthetical_name():
    text = (
        "Kathy              en_US    # Hello! My name is Kathy.\n"
        "Eddy (English (US)) en_US    # Hello! My name is Eddy.\n"
        "Zoe (Premium)       en_US    # Hello! My name is Zoe.\n"
    )
    assert parse_say_list(text) == {"Kathy", "Eddy (English (US))", "Zoe (Premium)"}


def test_narrator_is_seated_before_whoever_is_listed_first():
    cast = _cast({
        "seila": _speaker("adult_female"),
        "narrator": _speaker("narrator"),
    })
    planned, errors, reused = plan(cast, INSTALLED)
    assert errors == []
    assert reused == {}
    assert planned["narrator"] == "Zoe (Premium)"
    assert planned["seila"] == "Ava (Premium)"


def test_file_order_seats_the_carrier_ahead_of_a_one_line_man():
    cast = _cast({
        "gladias": _speaker("adult_male"),
        "febric": _speaker("teen_male"),
        "anonymous": _speaker("adult_male"),
    })
    planned, errors, _reused = plan(cast, INSTALLED)
    assert errors == []
    assert planned == {
        "gladias": "Evan (Enhanced)",
        "febric": "Nathan (Enhanced)",
        "anonymous": "Tom (Enhanced)",
    }


def test_missing_premium_names_the_download():
    cast = _cast({"narrator": _speaker("narrator", "Kathy")})
    errors = assignment_errors(cast, {"Kathy"})
    assert any("Download Zoe (Premium)" in err for err in errors)


def test_a_boy_is_not_seated_on_the_compact_voice():
    errors = assignment_errors(
        _cast({"zven": _speaker("child_male", "Junior")}),
        INSTALLED,
    )
    assert any("Nathan (Enhanced)" in err for err in errors)


def test_a_second_boy_does_not_get_eloquence():
    installed = {"Nathan (Enhanced)", "Tom (Enhanced)", "Eddy (English (US))"}
    cast = _cast({
        "zven": _speaker("child_male", "Nathan (Enhanced)"),
        "drone_boy": _speaker(
            "child_male",
            "Eddy (English (US))",
            catalog_exhausted=True,
            notes="Junior is the only child boy in the catalog.",
        ),
    })
    errors = assignment_errors(cast, installed)
    assert any("Tom (Enhanced)" in err for err in errors)
    assert not any("assigns Eddy" in err for err in errors)


def test_reed_is_refused_and_the_error_names_the_reuse():
    installed = {"Evan (Enhanced)", "Reed (English (US))"}
    cast = _cast({
        "gladias": _speaker("adult_male", "Evan (Enhanced)"),
        "fin": _speaker("adult_male", "Reed (English (US))"),
    })
    errors = assignment_errors(cast, installed)
    assert any(
        "reuse Evan (Enhanced)" in err and "voice_reused" in err for err in errors
    )


def test_labeled_reuse_of_a_human_voice_passes():
    installed = {"Evan (Enhanced)", "Reed (English (US))"}
    cast = _cast({
        "gladias": _speaker("adult_male", "Evan (Enhanced)"),
        "fin": _speaker(
            "adult_male",
            "Evan (Enhanced)",
            voice_reused=True,
            notes="Voice reused. They are not in the same scene.",
            shares_scene_with=[],
        ),
    })
    assert assignment_errors(cast, installed) == []


def test_narrator_may_not_declare_the_pool_exhausted():
    cast = _cast({
        "narrator": _speaker(
            "narrator",
            "Kathy",
            catalog_exhausted=True,
            notes="Zoe is not installed.",
        ),
    })
    errors = assignment_errors(cast, {"Kathy"})
    assert any("Download Zoe (Premium)" in err for err in errors)


def test_novelty_stays_on_a_machine():
    cast = _cast({
        "hand_device": _speaker("machine", "Zarvox"),
        "gate_machine": _speaker("machine", "Albert"),
        "singer": _speaker("rough", "Ralph"),
        "yeller": _speaker("shout", "Fred"),
    })
    assert assignment_errors(cast, INSTALLED) == []


def test_british_narrator_does_not_receive_the_american_preference():
    cast = _cast({
        "narrator": _speaker("narrator", "Serena (Premium)", say_language="British"),
    })
    installed = INSTALLED | {"Serena (Premium)", "Daniel (Enhanced)"}
    planned, errors, _reused = plan(cast, installed)
    assert errors == []
    assert planned["narrator"] == "Serena (Premium)"


def test_machine_voice_reuses_across_non_overlapping_scenes():
    installed = INSTALLED | {"Trinoids"}
    cast = _cast({
        "hand_device": _speaker("machine", "Zarvox"),
        "gate_machine": _speaker("machine", "Albert"),
        "cafe_robot": _speaker("machine", "Trinoids"),
        "arena_pa": _speaker(
            "machine",
            "Albert",
            voice_reused=True,
            shares_scene_with=[],
            notes="Voice reused across chapters.",
        ),
    })
    assert assignment_errors(cast, installed) == []
