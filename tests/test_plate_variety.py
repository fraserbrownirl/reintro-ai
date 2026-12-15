"""A one-shot scene is not a prompt template wearing many ids."""

from validate_plate_variety import MIN_SHOTS_FOR_MIX, prefix_monoculture_error

SAME = "close-up insert, tight detail, grounded location light. close-up of a watch"


def test_one_plate_is_not_prompt_monoculture():
    assert prefix_monoculture_error([SAME]) is None


def test_a_full_segment_of_one_prefix_fails():
    err = prefix_monoculture_error([SAME] * MIN_SHOTS_FOR_MIX)
    assert err is not None
    assert "prompt monoculture" in err
