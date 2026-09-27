"""Description harvest must not mint a plate from a comma or a speech tag."""

from build_plates import is_excluded


def test_punctuation_is_not_a_plate():
    assert is_excluded({"text": "."})
    assert is_excluded({"text": " . "})


def test_split_quote_tag_is_not_a_plate():
    assert is_excluded({"text": ", he asked."})
    assert is_excluded({"text": ", the boy shouted excitedly."})
    assert is_excluded({"text": ", Febric made a point of reminding."})


def test_a_visible_act_stays_a_plate():
    assert is_excluded({"text": "Seila sighed."}) is None
    assert is_excluded({"text": "He opened the door."}) is None
