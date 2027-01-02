# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""diagnosis.py: what an application gives to the reader, written without the texts of the screen.

Windows, UI Automation and the window in front are fakes: these tests run everywhere."""

import os
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from grillo import diagnosis
from grillo import reader_text

TEXTS = ("Luisa", "segreto", "Saldo", "aiutino", "Etichetta")


class FakeWindows:
    SYSTEM, CHILDREN = diagnosis.Windows.SYSTEM, diagnosis.Windows.CHILDREN
    questions = diagnosis.Uia

    def visible(self, hwnd):
        return True

    def window(self, number):
        return number

    def about(self, pid):
        return f"Started as administrator: {self.elevated(pid)}"

    def __init__(self, front=5):
        self.front = front

    def in_front(self):
        return self.front

    def pid(self, hwnd):
        return 70

    def title(self, hwnd):
        return "Lettera a Luisa"

    def class_name(self, hwnd):
        return "Notepad"

    def program(self, pid):
        return "notepad.exe"

    def version(self, pid):
        return "10.0.1"

    def elevated(self, pid=None):
        return "no"

    def children(self, hwnd):
        return [6]


ELEMENT = {"nome": "Scrivi a Luisa", "tipo": 50004, "ha_valore": True, "valore": "testo segreto", "pid": 70,
           "aiuto": "aiutino", "classe": "Edit", "colonne": ["Saldo 12"], "id_auto": "15"}


class FakeEvents:
    LINE = 3

    def __init__(self, wrong=None):
        self.wrong = wrong

    def uia(self):
        walker = SimpleNamespace(GetFirstChildElementBuildCache=lambda el, c: ELEMENT if el == "root" else None,
                                 GetNextSiblingElementBuildCache=lambda el, c: None)
        return SimpleNamespace(ElementFromHandle=lambda h: "root", ControlViewWalker=walker,
                               GetFocusedElementBuildCache=self._focused)

    def _focused(self, cache):
        if self.wrong:
            raise self.wrong
        return ELEMENT

    def cache(self):
        return None

    def describe(self, el):
        return dict(el)

    def walk(self, el, where):
        return None

    def _focus_text(self):
        zone = SimpleNamespace(ExpandToEnclosingUnit=lambda unit: None, GetText=lambda n: "riga con il segreto")
        return None, SimpleNamespace(Clone=lambda: zone), None

    def descendants(self, hwnd):
        return [dict(ELEMENT)]


@pytest.fixture
def program(monkeypatch):
    """The fakes in place of Windows; returns a function that changes them."""
    labels = SimpleNamespace(name=lambda d: "Etichetta" if d.get("pid") else None)
    monkeypatch.setattr(reader_text, "LABELS", labels)
    reader = SimpleNamespace(phrase=reader_text.phrase, ROLES=reader_text.ROLES, _CONTAINERS=set(), LABELS=labels)
    monkeypatch.setattr(diagnosis, "WAIT_FIRST", 0.01)
    monkeypatch.setattr(diagnosis, "WAIT_SECOND", 0.01)

    def use(w=None, events=None):
        tools = (w or FakeWindows(), events or FakeEvents(), reader, 3)
        monkeypatch.setattr(diagnosis, "load", lambda: tools)
        monkeypatch.setattr(diagnosis, "listen", lambda *a: [])
        return tools
    use()
    return use


def photograph(hwnd=5, **k):
    lines = []
    diagnosis.photograph(lines.append, hwnd, **k)
    return "\n".join(lines)


def test_the_photograph_holds_only_the_length_of_the_texts(program):
    out = photograph()
    assert "notepad.exe" in out and "version 10.0.1" in out and "class Edit" in out
    assert f"title «<{len('Lettera a Luisa')} characters>»" in out
    assert f"<{len('Scrivi a Luisa')} characters>" in out and "--- reading 2 ---" in out
    assert [t for t in TEXTS if t in out] == []


def test_with_texts_they_are_there(program):
    out = photograph(texts=True)
    assert "Lettera a Luisa" in out and "testo segreto" in out


def test_an_error_does_not_bring_a_text_with_it(program):
    program(events=FakeEvents(ValueError("bad value: testo segreto")))
    out = photograph()
    assert "ValueError" in out and "segreto" not in out
    assert "segreto" in photograph(texts=True)


def test_a_window_no_longer_in_front_is_read_all_the_same(program):
    program(FakeWindows(front=9))
    out = photograph()
    assert "no longer in front" in out and "Tree: 1 elements" in out and "Focus:" not in out


def test_without_a_window_the_one_in_front_is_read(program):
    assert "Tree: 1 elements" in photograph(0) and "no longer in front" not in photograph(0)


def run_recorder(stop_after=0.2, seconds=30.0, **k):
    lines, stop = [], threading.Event()
    recorder = diagnosis.Recorder(lines.append, **k)
    threading.Timer(stop_after, stop.set).start()
    begin = time.monotonic()
    recorder.run(stop, seconds)
    return lines, time.monotonic() - begin - stop_after


def test_the_recorder_writes_the_windows_visited(program):
    w = FakeWindows(front=5)
    program(w)
    threading.Timer(0.5, lambda: setattr(w, "front", 8)).start()
    lines, __ = run_recorder(stop_after=1.5)
    out = "\n".join(lines)
    assert out.count("WINDOW: notepad.exe") == 2 and "Windows examined: 2" in out
    assert [t for t in TEXTS if t in out] == []


def test_the_first_window_of_the_recorder_is_read_also_from_behind(program):
    program(FakeWindows(front=0))
    lines, __ = run_recorder(stop_after=0.5, first=5)
    assert any("Tree: 1 elements" in line for line in lines)


def test_the_recorder_stops_at_once_even_on_a_window_that_does_not_answer(program, monkeypatch):
    monkeypatch.setattr(diagnosis, "diagnose_window", lambda *a, **k: time.sleep(20))
    lines, late = run_recorder()
    assert late < 1.0 and any("Windows examined" in line for line in lines)


def test_nothing_is_written_after_the_end(program, monkeypatch):
    go = threading.Event()

    def slow(w, events, reader, few, write, *a, **k):
        go.wait(5)
        write("late")

    monkeypatch.setattr(diagnosis, "diagnose_window", slow)
    lines, __ = run_recorder()
    before = list(lines)
    go.set()
    time.sleep(0.2)
    assert lines == before and "late" not in lines


def test_the_recorder_ends_by_itself(program):
    begin = time.monotonic()
    diagnosis.Recorder(lambda line: None).run(threading.Event(), 0.3)
    assert time.monotonic() - begin < 1.5


@pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")
def test_windows_says_the_program_and_its_version():
    import re

    w = diagnosis.Windows()
    assert w.program(os.getpid()).lower().startswith("python")
    assert re.fullmatch(r"3\.\d+\.\d+\.\d+", w.version(os.getpid()))
    assert w.version(4) == "-"  # the System process has no file


@pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")
def test_a_real_window_is_photographed(monkeypatch):
    import ctypes

    from grillo import events

    # diagnosis.load() adds the framework to what the process asks: after this test the others find all as before.
    monkeypatch.setattr(events, "PROPERTIES", dict(events.PROPERTIES))
    monkeypatch.setattr(events, "_single", None)
    monkeypatch.setattr(events, "_open_request", None)
    monkeypatch.setattr(diagnosis, "WAIT_FIRST", 0.1)
    monkeypatch.setattr(diagnosis, "WAIT_SECOND", 0.1)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateWindowExW.restype = ctypes.c_void_p
    user32.CreateWindowExW.argtypes = [ctypes.c_ulong, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ulong, *[ctypes.c_int] * 4,
                                       *[ctypes.c_void_p] * 4]
    hwnd = user32.CreateWindowExW(0, "Static", "Lettera a Luisa", 0x10000000, 0, 0, 200, 100, None, None, None, None)
    try:
        out = photograph_real(hwnd)
    finally:
        user32.DestroyWindow(ctypes.c_void_p(hwnd))
    assert "class Static" in out and "--- reading 2 ---" in out and "Luisa" not in out
    assert "ERROR" not in out, out


def photograph_real(hwnd):
    """On another thread, as report_run does: this one answers for the window."""
    import ctypes
    from ctypes import wintypes

    lines = []
    work = threading.Thread(target=diagnosis.photograph, args=(lines.append, hwnd), daemon=True)
    work.start()
    msg, end = wintypes.MSG(), time.monotonic() + 30
    while work.is_alive() and time.monotonic() < end:
        while ctypes.windll.user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
            ctypes.windll.user32.DispatchMessageW(ctypes.byref(msg))
        time.sleep(0.01)
    return "\n".join(lines)


def test_what_it_takes_from_the_reader_is_there():
    """The fakes hid it: a name moved out of the reader stopped the part about the focus."""
    import re
    from pathlib import Path

    from grillo import reader

    source = Path(diagnosis.__file__).read_text(encoding="utf-8")
    code = re.sub(r'"""[\s\S]*?"""', "", source)
    assert [n for n in set(re.findall(r"\breader\.(\w+)", code)) if not hasattr(reader, n)] == []


def test_the_part_about_the_focus_says_whether_it_is_a_text(program):
    out = photograph()
    assert "a text to read with the arrows: yes" in out and "at the cursor: exposed, line «<19 characters>»" in out
    assert "ERROR in «focus»" not in out


def test_the_line_of_a_classic_field_is_asked_as_the_reader_does(program):
    """An Edit without TextPattern (Notepad of Windows 10): the reader reads it with its messages."""
    events = FakeEvents()
    events._focus_text = lambda: (None, None, SimpleNamespace(at_cursor=lambda unit: "riga con il segreto"))
    program(events=events)
    assert "at the cursor: a classic field, line «<19 characters>»" in photograph()
