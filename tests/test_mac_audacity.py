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


def test_command_shift_z_is_redo():
    """Audacity on the Mac redoes with Command+Shift+Z: Command+Y is not its shortcut."""
    m = module()
    assert m.command_kind(ord("Z"), *CMD) == "undo" and m.command_kind(ord("Z"), *CMD_SHIFT) == "redo"
    assert m.command_kind(ord("Y"), *CMD) is None
    assert m.command_kind(ord("X"), *CMD) == "cut" and m.command_kind(ord("X"), *CMD_SHIFT) is None


def test_audacity_has_its_module_on_the_mac():
    from grillo.app_modules import Registry

    assert Registry.stock(None, window_name=lambda w: "audacity").for_device({}, 1).name == "audacity"


@pytest.mark.parametrize("down, expected", [
    ({0x5B}, (True, False, False)),          # Command is what Control is on Windows
    ({0x5B, 0xA0}, (True, True, False)),
    ({0xA2}, (False, False, True)),          # Control is not: no command of the module
    (set(), (False, False, False)),
])
def test_command_reaches_the_module_as_control(monkeypatch, down, expected):
    """From the key pressed to the kind of command: the job of the reader, and what it gives the module."""
    import inspect

    from grillo import reader

    jobs = []
    r = reader.Reader.__new__(reader.Reader)
    r.with_voiceover = False
    r.voice = types.SimpleNamespace(silence=lambda: None)
    r.keys = types.SimpleNamespace(_down=down)
    r._q = types.SimpleNamespace(put=jobs.append)
    r._on_key(0x58, "")
    given = inspect.signature(reader.Reader._key).bind(r, *jobs[0][1:])
    given.apply_defaults()
    a = given.arguments
    assert a["from_bar"] is False
    assert reader._command_modifiers(a["ctrl"], a["shift"], a["alt"], a["cmd"]) == expected
