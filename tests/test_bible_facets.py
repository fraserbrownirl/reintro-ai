"""Shared look facets match words, not substrings inside other words."""

from harvest_character_bible import harvest_facets


def test_hat_is_not_what():
    units = [
        {"id": "u1", "bucket": "narration", "text": "What about Ada?"},
        {"id": "u2", "bucket": "narration", "text": "Ada wore a hat."},
    ]
    rows = harvest_facets(units, r"\bAda\b")
    wardrobe = [r["quote"] for r in rows if r["category"] == "wardrobe"]
    assert wardrobe == ["Ada wore a hat."]


def test_stand_is_not_understand():
    units = [
        {"id": "u1", "bucket": "narration", "text": "Ada understood the gate."},
        {"id": "u2", "bucket": "narration", "text": "Ada stands by the gate."},
    ]
    rows = harvest_facets(units, r"\bAda\b")
    gestures = [r["quote"] for r in rows if r["category"] == "gesture_bearing"]
    assert gestures == ["Ada stands by the gate."]
