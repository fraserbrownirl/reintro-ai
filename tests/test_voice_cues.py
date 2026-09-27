"""Stated vocal facts are cues. Function words in front of "voice" are not."""

from harvest_voice_cast import harvest


def test_quality_word_before_voice_is_a_cue():
    cues = harvest([
        {"id": "u1", "bucket": "narration", "text": "She heard the gnarly voice of the singer."},
    ])
    assert [(c["trait"], c["unit_n"]) for c in cues] == [("voice_quality", 1)]


def test_the_voice_alone_is_not_a_cue():
    cues = harvest([
        {"id": "u1", "bucket": "narration", "text": "She heard the voice from the hall."},
    ])
    assert cues == []


def test_a_does_not_swallow_an_adjective():
    angry = harvest([
        {"id": "u1", "bucket": "narration", "text": "She heard an angry voice."},
    ])
    assert len(angry) == 1
    bare = harvest([
        {"id": "u1", "bucket": "narration", "text": "She heard a voice."},
    ])
    assert bare == []


def test_whisper_and_shout_are_delivery_cues():
    cues = harvest([
        {"id": "u1", "bucket": "narration", "text": "He kept whispering so nothing left his lips."},
        {"id": "u2", "bucket": "narration", "text": "The boy shouted excitedly."},
        {"id": "u3", "bucket": "narration", "text": "She said softly."},
    ])
    assert [c["unit_n"] for c in cues] == [1, 2, 3]
    assert {c["trait"] for c in cues} == {"voice_quality"}
