# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Audacity on macOS (grillo/mac/audacity.py): the two fields of the selection toolbar, which have no identifier there,
and Command in place of Control. The window is a fake tree with what Audacity 3.7.9 showed live on macOS 15."""

import sys
import types

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")

CMD, CMD_SHIFT = (True, False, False), (True, True, False)


class El:
    def __init__(self, role, title="", *children):
        self.values = {"AXRole": role, "AXTitle": title, "AXChildren": list(children)}


def field(title, digits=9):
    return El("AXStaticText", title, *[El("AXStaticText", "0") for _ in range(digits)])


def window(start="Inizia 00 h 00 m 01.062 s", end="Fine 00 h 00 m 03.062 s"):
    return El("AXWindow", "prova", El("AXStaticText", "Pausa Pulsante non premuto"), El("AXButton", "Ferma"),
              El("AXLayoutArea", "Traccia vista", El("AXStaticText", "1 prova  Selezionata")),
              field(start), El("AXButton", "Configurazione"), field(end), El("AXUnknown", "Aggancia"),
              field("Posizione audio 00 h 00 m 01 s", 6))


@pytest.fixture
def mac(monkeypatch):
    """The fake window in front; asked: the questions put to the program."""
    from grillo.mac import audacity, ax

    state = types.SimpleNamespace(window=window(), hung=False, asked=[], now=100.0)

    def answer(el, name):
        state.asked.append(name)
        if state.hung:
            raise ax.Hung(name)
        return el.values.get(name) if el is not None else None

    monkeypatch.setattr(ax, "element", lambda w: state.window)
    monkeypatch.setattr(ax, "answer", answer)
    monkeypatch.setattr(ax, "attrs", lambda el, names, strict=False: [answer(el, n) for n in names])
    monkeypatch.setattr(audacity, "_now", lambda: state.now)
    return state


def module():
    from grillo.app_modules.audacity import AudacityModule

    return AudacityModule(None)


def read(m):
    from grillo.consequences import snapshot

    return {k: v.seconds for k, v in snapshot(m.fields(1)).items()}


def test_the_start_and_the_end_of_the_selection_are_read(mac):
    assert read(module()) == {"start": pytest.approx(1.062), "end": pytest.approx(3.062)}


def test_in_english_too(mac):
    mac.window = window("Start 00 h 01 m 00.000 s", "End 00 h 01 m 02.000 s")
    assert read(module()) == {"start": 60.0, "end": 62.0}


@pytest.mark.parametrize("labels", [("Inizia {}", "Lunghezza {}"), ("Lunghezza {}", "Fine {}"), ("Length {}", "Center {}")])
def test_a_length_or_a_centre_is_never_taken_for_the_start_or_the_end(mac, labels):
    """The toolbar can show other pairs: as on Windows, a field that is not there is not said."""
    first, second = (s.format("00 h 00 m 02.000 s") for s in labels)
    mac.window = window(first, second)
    assert read(module()) == {k: 2.0 for k, there in (("start", "Inizia" in first), ("end", "Fine" in second)) if there}


def test_the_audio_position_is_not_watched(mac):
    mac.window.values["AXChildren"] = mac.window.values["AXChildren"][-1:]
    assert read(module()) == {}


def test_a_field_found_is_read_with_one_question(mac):
    fields = module().fields(1)
    fields[0].source.read()
    mac.asked.clear()
    mac.window.values["AXChildren"][3].values["AXTitle"] = "Inizia 00 h 00 m 05.000 s"
    assert fields[0].source.read() == "Inizia 00 h 00 m 05.000 s"
    assert mac.asked == ["AXTitle"]


def test_a_toolbar_that_is_hidden_is_not_looked_for_at_every_key(mac):
    children, mac.window.values["AXChildren"] = mac.window.values["AXChildren"], []
    source = module().fields(1)[0].source
    assert source.read() is None
    mac.asked.clear()
    assert source.read() is None and mac.asked == []
    mac.window.values["AXChildren"] = children
    mac.now += 2
    assert source.read() is not None


def test_a_toolbar_closed_and_shown_again_is_found_again(mac):
    source = module().fields(1)[0].source
    source.read()
    old = mac.window
    mac.window = window("Inizia 00 h 00 m 09.000 s")
    for el in old.values["AXChildren"]:
        el.values["AXTitle"] = None  # the elements that went away answer nothing
    mac.now += 2
    assert source.read() == "Inizia 00 h 00 m 09.000 s"


def test_a_program_that_does_not_answer_is_asked_once(mac):
    from grillo.consequences import snapshot

    mac.hung = True
    fields = module().fields(1)
    assert snapshot(fields) == {} and len(mac.asked) == 1
    assert fields[0].source.stalled


def test_one_search_finds_both_fields(mac):
    """Each field walked the whole window on its own."""
    read(module())
    assert mac.asked.count("AXChildren") <= 1 + len(mac.window.values["AXChildren"])


def test_with_the_toolbar_hidden_the_searches_are_few(mac):
    """Seen in review: with the toolbar hidden, or Audacity in another language, each field walked the whole window
    again every second."""
    mac.window.values["AXChildren"] = mac.window.values["AXChildren"][:3]
    fields = module().fields(1)
    searches = 0
    for _second in range(60):
        mac.asked.clear()
        for f in fields:
            f.source.read()
        searches += bool(mac.asked)
        mac.now += 1
    assert searches <= 9


def test_a_slow_program_does_not_hold_the_reader(mac, monkeypatch):
    """Every element answers after a while: the reader goes on, and what was found serves the next reading."""
    import time

    from grillo.consequences import snapshot
    from grillo.mac import ax

    quick = ax.attrs

    def slow(*args, **kw):
        time.sleep(0.1)
        return quick(*args, **kw)

    monkeypatch.setattr(ax, "attrs", slow)
    fields = module().fields(1)
    started = time.perf_counter()
    assert snapshot(fields) == {}
    assert time.perf_counter() - started < 0.5
    time.sleep(1.0)
    assert set(snapshot(fields)) == {"start", "end"}


def test_a_program_that_hangs_holds_the_reader_only_twice(mac, monkeypatch):
    """A cut can take half a second: one reading without an answer is not the last. After two, a pause."""
    import time

    from grillo.consequences import snapshot
    from grillo.mac import ax

    fields = module().fields(1)
    assert len(snapshot(fields)) == 2
    monkeypatch.setattr(ax, "answer", lambda el, name: time.sleep(1.0))
    started = time.perf_counter()
    for _reading in range(12):
        assert snapshot(fields) == {}
    assert time.perf_counter() - started < 0.9


def test_the_delete_key_of_the_mac_cuts():
    """The key above Return arrives as Backspace: only Fn with it is the Delete of Windows."""
    m = module()
    assert m.command_kind(0x08, False, False, False) == "cut" and m.command_kind(0x2E, False, False, False) == "cut"
    assert m.command_kind(0x08, False, True, False) is None


def test_command_shift_z_is_redo():
    """Audacity on the Mac redoes with Command+Shift+Z: Command+Y is not its shortcut."""
    m = module()
    assert m.command_kind(ord("Z"), *CMD) == "undo" and m.command_kind(ord("Z"), *CMD_SHIFT) == "redo"
    assert m.command_kind(ord("Y"), *CMD) is None
    assert m.command_kind(ord("X"), *CMD) == "cut" and m.command_kind(ord("X"), *CMD_SHIFT) is None


def test_audacity_has_its_module_on_the_mac():
    from grillo.app_modules import Registry

    assert Registry.stock(None, window_name=lambda w: "audacity").for_device({}, 1).name == "audacity"


@pytest.mark.parametrize("down, audacity, others", [
    ({0x5B}, (True, False, False), (False, False, False)),         # Command is what Control is on Windows
    ({0x5B, 0xA0}, (True, True, False), (False, True, False)),
    ({0xA2}, (False, False, True), (True, False, False)),          # Control is not: no command of Audacity
    (set(), (False, False, False), (False, False, False)),
])
def test_command_reaches_only_audacity_as_control(monkeypatch, down, audacity, others):
    """From the key pressed to the kind of command. The other modules are given Control as it is: the one that says
    what a key changed leaves out the keys with Alt, and would say nothing after Control and a key."""
    from grillo import reader
    from grillo.app_modules import Module

    given = []

    class Other(Module):
        def command_kind(self, vk, *modifiers):
            given.append(modifiers)

    class Audacity(type(module())):
        def command_kind(self, vk, *modifiers):
            given.append(modifiers)

    jobs = []
    r = reader.Reader.__new__(reader.Reader)
    r.with_voiceover = False
    r.voice = types.SimpleNamespace(silence=lambda: None)
    r.keys = types.SimpleNamespace(_down=down)
    r._q = types.SimpleNamespace(put=jobs.append)
    r._on_key(0x58, "")
    for m in (Audacity(None), Other(None)):
        r.module, r._fields, r._stable, r._last_element, r._selected = m, [object()], {}, None, ""
        r._consequence_gen, r._settler, r._settle_read, r._spoken = 0, None, None, []
        r._typing = types.SimpleNamespace(end=lambda: None)
        r._q = types.SimpleNamespace(put=lambda job: None)
        with pytest.MonkeyPatch.context() as mp:
            after = reader.Reader._after_key

            def stop(self, *args):
                after(self, *args)
                raise StopIteration  # the rest of the key is not about this

            mp.setattr(reader.Reader, "_after_key", stop)
            with pytest.raises(StopIteration):
                r._key(*jobs[0][1:])
    assert given == [audacity, others]


# --- a command while Audacity is busy: what the reader says ---------------------------------------------

@pytest.fixture
def busy(mac, monkeypatch, language):
    """command(vk, seconds, after, shift): the key pressed with Command, Audacity that answers nothing for those
    seconds and then shows the window `after`; gives what the reader has said, and its last values. held: seconds in
    which another question holds the reader, before its first reading; late: seconds after it for the new window;
    next_key: seconds after which another key is pressed, whatever has been read."""
    import queue
    import threading
    import time

    from grillo import reader
    from grillo.consequences import snapshot
    from grillo.mac import audacity, ax

    monkeypatch.setattr(audacity, "_now", time.perf_counter)
    free_at, quick = [0.0], ax.answer

    def answer(el, name):
        wait = free_at[0] - time.perf_counter()
        if wait > 0:
            time.sleep(min(wait, 1.5))
            if wait > 1.5:
                raise ax.Hung
        return quick(el, name)

    monkeypatch.setattr(ax, "answer", answer)
    r, said = reader.Reader.__new__(reader.Reader), []
    r.voice = types.SimpleNamespace(say=lambda text, **how: said.append(text))
    r.braille = types.SimpleNamespace(message=lambda *what: None)
    r._q, r.module = queue.SimpleQueue(), module()
    r._consequence_gen, r._settler, r._settle_read, r._settle_next, r._spoken = 0, None, None, None, []
    mac.window = window("Inizia 00 h 00 m 05.000 s", "Fine 00 h 00 m 05.000 s")
    r._fields = r.module.fields(1)
    r._stable = snapshot(r._fields)

    def command(vk, seconds, after=None, shift=False, held=0.0, late=0.0, next_key=float("inf")):
        t = time.perf_counter()
        free_at[0] = t + seconds
        def done():
            for el, new in zip(mac.window.values["AXChildren"], (after or mac.window).values["AXChildren"]):
                el.values.update(AXTitle=new.values["AXTitle"])

        r._after_key(vk, True, shift, False, t)
        time.sleep(held)
        threading.Timer(late, done).start() if late else done()
        r._consequence(*r._q.get_nowait()[1:])
        while r._settle_next and time.perf_counter() < t + next_key:
            time.sleep(max(0.0, r._settle_next[0] - time.perf_counter()))
            r._consequence(*r._settle_next[1:])
        return list(said), {k: v.seconds for k, v in r._stable.items()}

    return command


AT_ONE = ("Inizia 00 h 00 m 01.000 s", "Fine 00 h 00 m 01.000 s")


@pytest.mark.parametrize("vk, shift, name", [(ord("Z"), False, "undo"), (ord("Z"), True, "redo"), (ord("I"), False, "split")])
@pytest.mark.parametrize("seconds", [0.0, 0.2, 0.9])
def test_a_command_is_never_confirmed_with_the_values_of_before(busy, vk, shift, name, seconds):
    """Seen in review: Audacity busy for 0.9 seconds after Command+Z, «Undone. Cursor at 0:05.0» and the cursor was at
    0:01. A reading without an answer kept the old values, taken for values that had not changed."""
    from grillo.app_modules.audacity import AudacityModule
    from grillo.consequences import Value

    said, values = busy(vk, seconds, window(*AT_ONE), shift)
    one = {k: Value("", 1.0) for k in ("start", "end")}
    assert said == [AudacityModule(None).consequence(name, one, one)]
    assert values == {"start": 1.0, "end": 1.0}


def test_a_command_that_moves_nothing_is_confirmed_when_audacity_answers(busy):
    said, _values = busy(ord("I"), 0.9)
    assert len(said) == 1 and ("0:05" in said[0])


def test_if_audacity_never_answers_nothing_is_said(busy):
    import time

    started = time.perf_counter()
    said, _values = busy(ord("Z"), 60.0)
    assert said == [] and time.perf_counter() - started < 5


def test_with_the_toolbar_closed_the_old_position_is_not_said(busy):
    said, _values = busy(ord("Z"), 0.0, window("Pausa", "Ferma"))
    assert said == []


@pytest.mark.parametrize("late", [0.0, 0.08])
@pytest.mark.parametrize("vk, shift, name", [(ord("Z"), False, "undo"), (ord("Z"), True, "redo")])
def test_a_reader_held_by_the_busy_program_still_says_the_command(busy, vk, shift, name, late):
    """Seen live: with Audacity busy for 0.9 seconds the question about the focus held the reader, whose first reading
    came after SETTLE_MAX: it saw the new values once, and gave up. Nor is that first reading a confirmation."""
    from grillo.app_modules.audacity import AudacityModule
    from grillo.consequences import Value

    said, values = busy(vk, 0.0, window(*AT_ONE), shift, held=0.9, late=late)
    one = {k: Value("", 1.0) for k in ("start", "end")}
    assert said == [AudacityModule(None).consequence(name, one, one)]
    assert values == {"start": 1.0, "end": 1.0}


@pytest.mark.parametrize("next_key", [float("inf"), 0.5])
def test_the_values_of_before_a_long_silence_are_forgotten(busy, next_key):
    """Seen in review: nothing said after an undo that took too long, but then a cut with no selection said the
    length of the selection there was before the undo."""
    two = window("Inizia 00 h 00 m 05.000 s", "Fine 00 h 00 m 07.000 s")
    said, _values = busy(ord("Z"), 0.0, two)
    heard = len(said)
    assert busy(ord("Z"), 2.9 if next_key > 1 else 0.9, window(*AT_ONE), next_key=next_key)[0][heard:] == []
    said, values = busy(ord("X"), 0.0 if next_key > 1 else 0.5, window(*AT_ONE))
    assert said[heard:] == [] and values == {"start": 1.0, "end": 1.0}
    said, values = busy(ord("Z"), 0.0, window("Inizia 00 h 00 m 00.000 s", "Fine 00 h 00 m 00.000 s"))
    assert len(said) == heard + 1   # from here on as always
