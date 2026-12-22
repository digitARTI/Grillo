import numpy as np

from grillo.endpointer import FRAME, Endpointer


def frames(*probs):
    return [np.full(FRAME, p, np.float32) for p in probs]


def fake(f):
    return float(f[0])


def test_speech_starts_after_three_loud_frames():
    e = Endpointer(fake)
    assert [e.feed(f) for f in frames(0.9, 0.9)] == [None, None]
    assert e.feed(frames(0.9)[0]) == ("start", None)


def test_the_utterance_ends_after_700_ms_of_silence_with_its_pre_roll():
    e = Endpointer(fake)
    events = [e.feed(f) for f in frames(*([0.1] * 5 + [0.9] * 10 + [0.1] * 22))]
    kind, audio = events[-1]
    assert kind == "end" and len(audio) == (5 + 10 + 22) * FRAME
    assert events[7] == ("start", None)
    assert all(ev is None for ev in events[:7] + events[8:-1])


def test_a_short_pause_does_not_end_it():
    e = Endpointer(fake)
    events = [e.feed(f) for f in frames(*([0.9] * 5 + [0.1] * 15 + [0.9] * 5))]
    assert not any(ev and ev[0] == "end" for ev in events)


SECOND = 16000 / FRAME


def test_a_long_sentence_is_not_cut_in_the_middle():
    """At 30 seconds it was handed over as finished: the rest was another request, and got «Wait until I have
    finished»."""
    e = Endpointer(fake)
    talk = int(45 * SECOND)
    assert [ev for ev in (e.feed(f) for f in frames(*([0.9] * talk))) if ev] == [("start", None)]
    ends = [e.feed(f) for f in frames(*([0.1] * 11))]
    assert ends[-1] and ends[-1][0] == "end" and len(ends[-1][1]) == (talk + 11) * FRAME


def test_after_30_seconds_a_breath_is_enough_but_not_before():
    e = Endpointer(fake)
    breath = [0.1] * 11
    assert all(e.feed(f) is None or f[0] > 0.5 for f in frames(*([0.9] * int(20 * SECOND) + breath)))
    ends = [e.feed(f) for f in frames(*([0.9] * int(12 * SECOND) + breath))]
    assert ends[-1] and ends[-1][0] == "end"


def test_a_noise_that_never_ends_is_cut_at_90_seconds():
    e = Endpointer(fake)
    n = int(90 * SECOND) + 5
    ends = [i for i, f in enumerate(frames(*([0.9] * n))) if (ev := e.feed(f)) and ev[0] == "end"]
    assert len(ends) == 1 and ends[0] > 89 * SECOND


def test_reset_forgets_a_started_utterance():
    e = Endpointer(fake)
    for f in frames(*([0.9] * 5)):
        e.feed(f)
    e.reset()
    assert all(e.feed(f) is None for f in frames(*([0.1] * 30)))


def test_silero_probability_is_loaded_lazily_and_once(monkeypatch):
    import sys
    import types

    from grillo import endpointer

    calls = []
    vad = types.ModuleType("faster_whisper.vad")
    vad.get_vad_model = lambda: calls.append(1) or (lambda frame: [0.25])
    fw = types.ModuleType("faster_whisper")
    fw.vad = vad
    monkeypatch.setitem(sys.modules, "faster_whisper", fw)
    monkeypatch.setitem(sys.modules, "faster_whisper.vad", vad)
    monkeypatch.setattr(endpointer, "_model", None)
    assert calls == []
    p = endpointer.silero_probability()
    assert p(np.zeros(FRAME, np.float32)) == 0.25
    endpointer.silero_probability()
    assert calls == [1]


def test_silero_probability_gives_the_model_a_copy(monkeypatch):
    import sys
    import types

    from grillo import endpointer

    def model(x):
        x[-64:] = 0
        return [0.9]

    vad = types.ModuleType("faster_whisper.vad")
    vad.get_vad_model = lambda: model
    fw = types.ModuleType("faster_whisper")
    fw.vad = vad
    monkeypatch.setitem(sys.modules, "faster_whisper", fw)
    monkeypatch.setitem(sys.modules, "faster_whisper.vad", vad)
    monkeypatch.setattr(endpointer, "_model", None)
    frame = np.ones(FRAME, np.float32)
    endpointer.silero_probability()(frame)
    assert frame.min() == 1.0
    e = Endpointer(endpointer.silero_probability())
    out = [e.feed(np.ones(FRAME, np.float32)) for _ in range(3)]
    assert out[-1] == ("start", None)


def test_feed_keeps_its_own_copy_of_the_frame():
    e = Endpointer(lambda f: 0.9 if f[0] else 0.1)
    buf = np.ones(FRAME, np.float32)
    for _ in range(3):
        e.feed(buf)
    buf[:] = 0
    for _ in range(21):
        e.feed(buf)
    kind, audio = e.feed(buf)
    assert kind == "end" and audio[:FRAME].min() == 1.0


def test_the_pre_roll_is_capped_at_10_frames():
    e = Endpointer(fake)
    events = [e.feed(f) for f in frames(*([0.1] * 15 + [0.9] * 5 + [0.1] * 22))]
    assert len(events[-1][1]) == (10 + 2 + 22) * FRAME  # the pre-roll holds the 3 loud frames too


def test_a_second_utterance_after_an_end():
    e = Endpointer(fake)
    seq = ([0.9] * 5 + [0.1] * 22) * 2
    ends = [ev for ev in (e.feed(f) for f in frames(*seq)) if ev and ev[0] == "end"]
    assert len(ends) == 2


def test_silero_real_model_smoke():
    pytest = __import__("pytest")
    pytest.importorskip("faster_whisper")
    from grillo import endpointer

    endpointer._model = None
    x = np.zeros(FRAME, np.float32)
    p = endpointer.silero_probability()(x)
    assert 0.0 <= p <= 1.0 and not x.any()


def test_the_end_says_how_much_of_it_is_speech():
    e = Endpointer(fake)
    events = [e.feed(f) for f in frames(*([0.1] * 10 + [0.9] * 8 + [0.4] * 3 + [0.9] * 2 + [0.1] * 22))]
    kind, audio = events[-1]
    assert kind == "end"
    assert abs(audio.speech_seconds - 10 * FRAME / 16000) < 1e-9  # loud frames only: not the pre-roll, not 0.4


def test_a_short_reply_right_after_an_unmute_is_measured_whole():
    """«sì» said at once: the pre-roll is empty (reset at every mute), five frames of voice."""
    e = Endpointer(fake)
    e.reset()
    kind, audio = [e.feed(f) for f in frames(*([0.9] * 5 + [0.1] * 22))][-1]
    assert kind == "end" and abs(audio.speech_seconds - 0.16) < 1e-9
