# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the per-program module registry (grillo/app_modules): which module applies to an element, and what
the default module does. They run everywhere: the registry loads nothing from Windows until needed."""

from grillo.app_modules import Module, Registry


class Java(Module):
    name, classes = "java", ("SunAwt",)


class Web(Module):
    name, programs = "web", frozenset({"msedge", "chrome"})


def registry(program=""):
    asked = []

    def window_name(h):
        asked.append(h)
        return program

    r = Registry([Java(None), Web(None)], Module(None), window_name)
    r.asked = asked
    return r


def test_without_anything_the_default_counts():
    assert registry().for_device({"classe": "Edit"}, 1).name == "predefinito"
    assert registry().for_device(None, 0).name == "predefinito"


def test_the_element_class_chooses_java_in_any_program():
    assert registry("javaw").for_device({"classe": "SunAwtFrame"}, 1).name == "java"
    assert registry("msedge").for_device({"classe": "SunAwtCanvas"}, 1).name == "java"   # the class wins


def test_the_window_program_chooses_the_web():
    assert registry("msedge").for_device({"classe": "Chrome_RenderWidgetHostHWND"}, 1).name == "web"
    assert registry("teams").for_device({"classe": "Chrome_RenderWidgetHostHWND"}, 1).name == "predefinito"


def test_the_program_is_asked_once_and_only_if_needed():
    r = registry("msedge")
    r.for_device({"classe": "SunAwtFrame"}, 5)
    assert r.asked == []                       # decided by the class: the process is not needed
    r.for_device({"classe": "Edit"}, 5)
    assert r.asked == [5]


def test_the_default_is_found_in_the_registry():
    r = registry()
    assert r.default.name == "predefinito"


def test_default_writes_and_reads_at_the_cursor():
    m = Module(None)
    assert m.can_write({"tipo": 50004}) and m.reads_at_cursor({"tipo": 50030})
    assert m.can_write({"paragrafo": True}) and not m.reads_at_cursor({"paragrafo": True})
    assert not m.can_write({"tipo": 50000}) and not m.reads_at_cursor({"tipo": 50000})


def test_default_the_bar_follows_the_cursor_where_you_write_but_not_in_passwords():
    m = Module(None)
    assert m.follows_bar_cursor({"tipo": 50004})
    assert not m.follows_bar_cursor({"tipo": 50004, "password": True})
    assert not m.follows_bar_cursor({"tipo": 50000})


def test_default_rotor_context():
    m = Module(None)
    assert m.rotor_context({"tipo": 50004}, 1) == "testo"
    assert m.rotor_context({"paragrafo": True}, 1) == "testo"
    assert m.rotor_context({"tipo": 50000}, 1) == "altro"


def test_default_does_not_touch_the_focus_or_the_page():
    m = Module(None)
    d = {"tipo": 50000}
    assert m.focus_now(d, 1) is d and m.on_focus(d, 1) is False and m.read_from_here() is False
    assert m.released() is None
    assert m.menu_open(None) is False and m.menu_open({"tipo": 50000}) is False


class Console(Module):
    name, window_classes = "console", ("ConsoleWindowClass",)


def test_the_window_class_chooses_the_console():
    r = Registry([Java(None), Console(None), Web(None)], Module(None), lambda h: "cmd",
                 lambda h: "ConsoleWindowClass")
    assert r.for_device({"classe": "", "tipo": 50030}, 1).name == "console"
    assert r.for_device({"classe": "SunAwtFrame"}, 1).name == "java"          # the element wins
    r2 = Registry([Console(None), Web(None)], Module(None), lambda h: "msedge", lambda h: "Chrome_WidgetWin_1")
    assert r2.for_device({"classe": "x"}, 1).name == "web"


def test_without_window_class_the_old_registry_does_not_change():
    assert Registry([Web(None)], Module(None), lambda h: "msedge").for_device({}, 1).name == "web"


def test_the_default_echoes_shortcuts():
    assert Module(None).echoes_shortcuts()


def test_reaper_does_not_echo_shortcuts():
    from grillo.app_modules.reaper import ReaperModule
    m = ReaperModule(None)
    assert m.programs == frozenset({"reaper"}) and not m.echoes_shortcuts()


def test_the_default_module_watches_no_field_and_follows_no_command():
    m = Module(None)
    assert m.fields(1) == []
    assert m.command_kind(0x58, True, False, False) is None
    assert m.consequence("cut", {}, {}) is None
    assert m.report(1) is None


def test_the_default_confirms_no_command():
    assert Module(None).confirms("split") is False
