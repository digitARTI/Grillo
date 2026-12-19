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


def test_a_very_long_utterance_is_cut_at_30_seconds():
    e = Endpointer(fake)
    n = int(30 * 16000 / FRAME) + 5
    assert any(ev and ev[0] == "end" for ev in (e.feed(f) for f in frames(*([0.9] * n))))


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
