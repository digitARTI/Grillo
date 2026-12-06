# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the per-program modules inside the Reader: the Reader asks the module, and the Java and web modules do
what the Reader used to do by itself. They need Windows; elsewhere they are skipped."""

import sys
import time
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

FRAME = {"nome": "audit-grillo swing", "tipo": 50032, "classe": "SunAwtFrame", "rect": (0, 0, 400, 500), "hwnd": 77,
           "pid": 5, "abilitato": True}
JAVA_CHECKBOX = {"java": True, "nome": "Accetto la prova", "tipo": 50002, "ha_spunta": True, "spunta": 0, "hwnd": 77,
                "pid": 0, "rect": (5, 40, 120, 20), "abilitato": True}


@pytest.fixture
def reader():
    from grillo import reader  # really imported: if it breaks, the test fails instead of skipping

    return reader


@pytest.fixture
def app_modules():
    from grillo import app_modules

    return app_modules


def _injected(app_modules, program=""):
    """Just enough of a Reader for the modules: the fake Java bridge and web page."""
    f = SimpleNamespace(java=SimpleNamespace(focus_now=lambda hwnd: None, menu_open=lambda: False, ready_since=0.0,
                                             text_at_cursor=lambda unit: "dal ponte"),
                        _verify=0.0)
    f.app_modules = app_modules.Registry.stock(f, window_name=lambda h: program)
    f.module = f.app_modules.default
    return f


# --- Java ---------------------------------------------------------------------------------------

def test_the_java_frame_chooses_the_java_module(app_modules):
    f = _injected(app_modules)
    assert f.app_modules.for_device(FRAME, 0).name == "java"
    assert f.app_modules.for_device({"classe": "Edit"}, 0).name == "predefinito"


def test_the_java_module_asks_the_bridge_who_has_the_focus(app_modules):
    f = _injected(app_modules)
    asked = []
    f.java.focus_now = lambda hwnd: asked.append(hwnd) or dict(JAVA_CHECKBOX)
    assert f.app_modules.for_device(FRAME, 0).focus_now(dict(FRAME), 0)["nome"] == "Accetto la prova" and asked == [77]


def test_with_the_bridge_just_started_and_mute_it_looks_again(app_modules):
    f = _injected(app_modules)
    f.java.ready_since = time.perf_counter()
    assert f.app_modules.for_device(FRAME, 0).focus_now(dict(FRAME), 0)["tipo"] == 50032 and f._verify > 0


def test_without_a_bridge_the_cursor_is_read_as_usual(app_modules, reader, monkeypatch):
    f = _injected(app_modules)
    java = f.app_modules.for_device(FRAME, 0)
    monkeypatch.setattr(reader.events, "text_at_cursor", lambda unit: "da UI Automation")
    assert java.text_at_cursor({"tipo": 50004}, 1) == "da UI Automation"
    assert java.text_at_cursor({"tipo": 50004, "java": True}, 1) == "dal ponte"


def test_the_bar_does_not_follow_the_java_cursor(app_modules):
    java = _injected(app_modules).app_modules.for_device(FRAME, 0)
    assert not java.follows_bar_cursor({"tipo": 50004, "java": True})
    assert java.follows_bar_cursor({"tipo": 50004})


def test_with_a_java_menu_open_the_spoken_voice_counts(app_modules):
    f = _injected(app_modules)
    java = f.app_modules.for_device(FRAME, 0)
    assert not java.menu_open({"menu_java": True})
    f.java.menu_open = lambda: True
    assert java.menu_open({"menu_java": True}) and not java.menu_open({"tipo": 50000})


# --- the Reader asks the module ----------------------------------------------------------------------

class Fake:
    """A module that answers in a recognizable way, to see that the Reader really asks it."""

    def __init__(self, app_modules, **answers):
        self.m = type("ModuloFinto", (app_modules.Module,), {"name": "finto", "classes": ("Finta",)})(None)
        for name, value in answers.items():
            setattr(self.m, name, value)


def test_the_reader_asks_the_element_module_for_the_focus(reader, app_modules, monkeypatch):
    fake = Fake(app_modules, focus_now=lambda d, window: {"nome": "dal modulo"}).m
    f = SimpleNamespace(app_modules=app_modules.Registry([fake], app_modules.Module(None), lambda h: ""))
    monkeypatch.setattr(reader.events, "focus_now", lambda: {"classe": "FintaClasse"})
    assert reader.Reader._focus_now(f) == {"nome": "dal modulo"}


def test_the_bar_follows_the_cursor_if_the_module_says_so(fake_reader, app_modules):
    done = []
    fake_reader._line_and_selection_to_braille = lambda: done.append(1)
    fake_reader._last_element = {"tipo": 50004}
    fake_reader.module = Fake(app_modules, follows_bar_cursor=lambda d: False).m
    fake_reader._cursor_to_bar(0.0)
    assert done == []
    fake_reader.module = app_modules.Module(None)
    fake_reader._cursor_to_bar(0.0)
    assert done == [1]


# --- the web page ------------------------------------------------------------------------------------

class FakePage:
    """Just enough of web.Page: it counts the exits and the focuses, and says whether it is inside a page."""

    def __init__(self):
        self.exits, self.focus, self.inside, self.typing, self.index = 0, [], True, False, None
        self.read_value = False

    def outside(self):
        self.exits += 1
        self.inside = False

    def on_focus(self, d, window):
        self.focus.append(d.get("nome"))
        self.inside = True
        return False

    def read_from_here(self):
        self.read_value = True
        return True


@pytest.fixture
def with_web(fake_reader, app_modules, reader):
    """The fake Reader with a fake page and a "foreground program" that the test chooses."""
    l = fake_reader
    l.web, l.keys = FakePage(), SimpleNamespace(quick_ones=None)
    l.program = ["msedge"]
    l.app_modules = app_modules.Registry.stock(l, window_name=lambda hwnd: l.program[0])
    l.module = l.app_modules.default
    return l


def test_the_browser_window_chooses_the_web_module(with_web):
    assert with_web.app_modules.for_device({"classe": "Chrome_RenderWidgetHostHWND"}, 1).name == "web"
    with_web.program[0] = "teams"
    assert with_web.app_modules.for_device({"classe": "Chrome_RenderWidgetHostHWND"}, 1).name == "predefinito"


def test_leaving_the_browser_the_page_exits_once(with_web):
    l = with_web
    l._focus_module({"nome": "Collegamento"})
    assert l.module.name == "web" and l.web.exits == 0
    l.program[0] = "notepad"
    l._focus_module({"nome": "Testo"})
    l._focus_module({"nome": "Testo"})
    assert l.module.name == "predefinito" and l.web.exits == 1


def test_outside_the_page_without_having_entered_it_you_do_not_leave(with_web):
    l = with_web
    l._focus_module({"nome": "Collegamento"})
    l.web.inside = False                      # the page was not in browse mode
    l.program[0] = "notepad"
    l._focus_module({"nome": "Testo"})
    assert l.web.exits == 0


def test_where_am_i_inside_the_page_does_not_leave(with_web, reader, monkeypatch):
    l = with_web
    l._focus_module({"nome": "Collegamento"})
    l.program[0] = "notepad"                # even if meanwhile the question goes to another window
    monkeypatch.setattr(reader.events, "focus_now", lambda: {"nome": "Collegamento", "tipo": 50005})
    l.where_am_i()
    assert l.module.name == "web" and l.web.exits == 0


def test_the_rotor_in_the_page_is_web_and_in_writing_is_text(with_web, reader, monkeypatch):
    l = with_web
    l._focus_module({"nome": "Collegamento"})
    l.web.index = SimpleNamespace(hwnd=reader.user32.GetForegroundWindow())
    l._last_element = {"tipo": 50005}
    assert l.rotor_context() == "web"
    l.web.typing = True
    assert l.rotor_context() == "testo"
    l.web.inside = False
    l._last_element = {"tipo": 50000}
    assert l.rotor_context() == "altro"


def test_read_all_in_the_page_is_done_by_the_page(with_web, reader, monkeypatch):
    l = with_web
    l._focus_module({"nome": "Collegamento"})
    monkeypatch.setattr(reader.events, "text_from_here", lambda: pytest.fail("non doveva leggere il documento"))
    l.read_from_here()
    assert l.web.read_value


def test_outside_the_browser_read_all_does_not_ask_the_page(with_web, reader, monkeypatch):
    l = with_web
    l.program[0] = "notepad"
    l._focus_module({"nome": "Testo"})
    monkeypatch.setattr(reader.events, "text_from_here", lambda: "Una frase.")
    l.read_from_here()
    assert not l.web.read_value and "Una frase." in l.voice.spoken


# --- writing and reading at the cursor -------------------------------------------------------------------

def _keyboard(l):
    l._word, l._line, l._read, l._formats, l._vk, l._key_at, l._verify = "", None, None, None, 0, 0.0, 0.0
    return l


def test_where_the_module_says_to_write_the_line_copy_follows_the_keys(fake_reader, app_modules):
    l = _keyboard(fake_reader)
    l._last_element, l._line = {"tipo": 50000}, ("ab", 1)
    l.module = Fake(app_modules, can_write=lambda d: True).m
    l._key(0x58, "x", 1.0)
    assert l._line == ("axb", 2)


def test_where_the_module_says_to_read_at_the_cursor_the_arrow_asks_for_reading(fake_reader, app_modules, reader):
    l = _keyboard(fake_reader)
    l._last_element = {"tipo": 50000}
    l.module = Fake(app_modules, reads_at_cursor=lambda d: True).m
    l._key(0x27, "", 1.0)
    assert l._read == (reader.events.CHARACTER, 1.0)
    l.module = app_modules.Module(None)
    l._key(0x27, "", 2.0)
    assert l._read is None


def test_the_rotor_in_the_text_asks_the_module_whether_to_read_at_the_cursor(fake_reader, app_modules, monkeypatch):
    l = _keyboard(fake_reader)
    monkeypatch.setattr(l, "_rotor_arrow", lambda vk, ctrl: None, raising=False)
    monkeypatch.setattr(l, "_rotor_show", lambda *a: None, raising=False)
    l._last_element = {"tipo": 50004}
    l.module = Fake(app_modules, reads_at_cursor=lambda d: False).m
    l.rotor_down()                      # in the text: characters, forward
    assert l._read is None


# --- Java from the bridge: the module stays Java even when the element comes from Java -------------------------------------

JAVA_FIELD = {"java": True, "nome": "Nome", "tipo": 50004, "classe": "Java", "hwnd": 77, "pid": 0,
              "rect": (5, 10, 120, 20), "abilitato": True}


def test_the_element_coming_from_the_bridge_stays_the_java_module_one(app_modules):
    f = _injected(app_modules, program="javaw")
    assert f.app_modules.for_device(dict(JAVA_FIELD), 0).name == "java"


def test_in_the_java_field_the_arrow_is_read_from_the_bridge(fake_reader, reader, monkeypatch):
    l = _keyboard(fake_reader)
    l.java = SimpleNamespace(text_at_cursor=lambda unit: "b", menu_open=lambda: False)
    monkeypatch.setattr(reader.events, "text_at_cursor", lambda unit: None)   # the frame knows nothing
    monkeypatch.setattr(reader.events, "line_and_position", lambda: None)
    l._focus_module(dict(JAVA_FIELD))
    l._last_element = dict(JAVA_FIELD)
    l._read = (reader.events.CHARACTER, 1.0)
    l._cursor(1.0)
    assert l.voice.spoken == ["b"]


def test_in_the_java_field_the_bar_does_not_follow_the_cursor(fake_reader):
    done = []
    fake_reader._line_and_selection_to_braille = lambda: done.append(1)
    fake_reader._focus_module(dict(JAVA_FIELD))
    fake_reader._last_element = dict(JAVA_FIELD)
    fake_reader._cursor_to_bar(0.0)
    assert done == []


# --- line, selection and Grillo+L go through the module ------------------------------------------------

def _text_module(app_modules):
    return Fake(app_modules, line_and_position=lambda d: ("riga dal modulo", 3),
                 selection=lambda d: "scelto dal modulo",
                 line_with_selection=lambda d: ("riga dal modulo", 3, (0, 4)),
                 text_at_cursor=lambda d, unit: "testo dal modulo").m


def test_the_selection_comes_from_the_module(fake_reader, app_modules, language):
    from grillo.i18n import _

    fake_reader.module = _text_module(app_modules)
    fake_reader.read_selection()
    assert fake_reader.voice.spoken == [_("Selected: {text}").format(text="scelto dal modulo")]
    if language == "it":
        assert fake_reader.voice.spoken == ["Selezionato: scelto dal modulo"]


def test_grillo_l_asks_the_module_for_the_line(fake_reader, app_modules):
    fake_reader.module = _text_module(app_modules)
    fake_reader._last_element = {"tipo": 50004}
    fake_reader.read_line()
    assert fake_reader.voice.spoken == ["testo dal modulo"]


def test_grillo_l_in_a_java_field_reads_from_the_bridge(fake_reader, app_modules):
    from grillo.app_modules.java import JavaModule

    fake_reader.java = SimpleNamespace(text_at_cursor=lambda unit: "riga di Java", menu_open=lambda: False)
    fake_reader.module = JavaModule(fake_reader)
    fake_reader._last_element = {"tipo": 50004, "java": True}
    fake_reader.read_line()
    assert fake_reader.voice.spoken == ["riga di Java"]


def test_on_focus_the_line_comes_from_the_module(fake_reader, app_modules):
    l = fake_reader
    l._focus_module = lambda d: None
    l.module = _text_module(app_modules)
    l._focus({"nome": "Campo", "tipo": 50004, "rect": (0, 0, 9, 9)}, 1.0)
    assert l._line == ("riga dal modulo", 3)


def test_the_line_with_the_selection_for_the_bar_comes_from_the_module(fake_reader, app_modules, fake_display):
    l = fake_reader
    l.braille.display = fake_display
    l._last_element = {"tipo": 50004}
    l.module = _text_module(app_modules)
    l._line_and_selection_to_braille()
    assert l._line == ("riga dal modulo", 3)
