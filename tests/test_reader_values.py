# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Up and down in a field: the line of a text that wraps is read, the new value of a spin box is said once, in voice
and on the braille bar. And the selection as the programs give it, spaces and line breaks included. They run on
macOS too (Reader.for_tests, with the answers of UI Automation faked)."""

import sys
import time
from types import SimpleNamespace

import pytest

from grillo.i18n import _, ngettext

WRAPPED = {"nome": "Note", "tipo": 50004, "rect": (0, 0, 200, 60), "hwnd": 3, "pid": 9, "ha_valore": True,
           "valore": "one line of text that the window wraps on two lines"}
SPIN = {"nome": "Copies", "tipo": 50004, "rect": (0, 0, 80, 20), "hwnd": 3, "pid": 9, "ha_valore": True, "valore": "5"}
UP, DOWN, RIGHT = 0x26, 0x28, 0x27


@pytest.fixture
def reader():
    return pytest.importorskip("grillo.reader")


@pytest.fixture
def field(fake_reader, reader, monkeypatch):
    """The reader in a field. now: what the program answers (the element with the focus, the cursor's line)."""
    l, now = fake_reader, SimpleNamespace(focus=dict(WRAPPED), line="", position=0)
    monkeypatch.setattr(reader, "_foreground", lambda: 3)
    monkeypatch.setattr(l, "_focus_now", lambda: dict(now.focus))
    monkeypatch.setattr(l, "_focus_module", lambda d: None)
    monkeypatch.setattr(l, "_say_suggestion", lambda d: False)
    monkeypatch.setattr(l.module, "on_focus", lambda d, window: False)
    monkeypatch.setattr(l.module, "text_at_cursor", lambda d, unit: now.line)
    monkeypatch.setattr(l.module, "line_and_position", lambda d: (now.line, now.position))
    monkeypatch.setattr(reader.events, "more_lines", lambda: False)
    monkeypatch.setattr(reader.menu, "opened", lambda class_name=None: False)

    def arrow(vk, before, after, line):
        """An arrow in the field before, which becomes after, with the cursor on line: the two looks of the reader."""
        l._last_element, l._vk, now.focus, now.line = dict(before), vk, dict(after), line
        l._read = (reader.events.LINE, 0.0)   # long ago: the wait for the suggestions is over
        l._cursor(1.0)
        l._look_again()
        return l.voice.spoken
    return l, now, arrow


# --- the line of a text that wraps ---------------------------------------------------------------------------

def test_the_line_of_a_soft_wrapped_text_is_read(field):
    l, now, arrow = field
    assert arrow(DOWN, WRAPPED, WRAPPED, "wraps on two lines") == ["wraps on two lines"]


@pytest.mark.parametrize("line, spoken", [("second line", "second line"), ("", None)])
def test_a_line_of_a_text_with_line_breaks_is_read(field, line, spoken):
    # Java areas: more_lines asks UI Automation, which sees only the frame.
    l, now, arrow = field
    area = {**WRAPPED, "valore": "first line\nsecond line\n"}
    assert arrow(DOWN, area, area, line) == [spoken or _("empty")]


def test_a_text_changed_by_itself_does_not_cover_the_line(field):
    l, now, arrow = field
    log = {**WRAPPED, "valore": "started\nfirst file"}
    grown = {**log, "valore": "started\nfirst file\nsecond file"}
    assert arrow(UP, log, grown, "first file") == ["first file"]


def test_a_soft_wrapped_text_changed_by_itself_does_not_cover_the_line(field):
    l, now, arrow = field
    grown = {**WRAPPED, "valore": WRAPPED["valore"] + " or three"}
    assert arrow(UP, WRAPPED, grown, "one line of text") == ["one line of text"]


def test_a_long_message_recalled_in_an_empty_field_is_said(field):
    l, now, arrow = field
    l._last_element, l._vk = {**WRAPPED, "valore": ""}, UP
    now.focus, now.line = dict(WRAPPED), "wraps on two lines"
    assert l._spun_value(dict(WRAPPED)) and l.voice.spoken == ["wraps on two lines"]


def test_a_long_text_changed_by_itself_is_not_a_value(field):
    l, now, arrow = field
    long = {**WRAPPED, "valore": "word " * 60}
    assert arrow(UP, long, {**long, "valore": "other " + long["valore"]}, "not in the part the program gives") == [
        "not in the part the program gives"]


# --- the spin box --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("line", ["", "6"])
def test_the_new_value_of_a_spin_box_is_said_once(field, line):
    l, now, arrow = field   # Java: the text is empty while it is replaced, or with the cursor at its end
    assert arrow(UP, SPIN, {**SPIN, "valore": "6"}, line) == ["6"]


def test_a_spin_box_whose_line_is_read_too_says_its_value_once(field, reader):
    # WinForms: the change of value arrives before the look at the cursor, which would read the same number.
    l, now, arrow = field
    l._last_element, l._vk = dict(SPIN), UP
    now.focus, now.line = {**SPIN, "valore": "6"}, "6"
    l._read = (reader.events.LINE, 0.0)
    l._look_again()
    l._cursor(1.0)
    assert l.voice.spoken == ["6"]


def test_a_spin_box_empty_halfway_says_only_the_value_it_settles_on(field, reader):
    l, now, arrow = field
    l._last_element, l._vk, now.focus, now.line = dict(SPIN), UP, {**SPIN, "valore": ""}, ""
    l._read = (reader.events.LINE, 0.0)
    l._cursor(1.0)
    assert l.voice.spoken == [] and l._read is None and l._verify > 0
    now.focus, now.line = {**SPIN, "valore": "6"}, "6"
    l._look_again()
    assert l.voice.spoken == ["6"]


def test_a_spin_box_at_its_limit_is_not_said_empty(field):
    l, now, arrow = field   # Java gives an empty line when the cursor is after the last character
    assert arrow(UP, SPIN, SPIN, "") == []


def test_the_new_value_goes_on_the_bar_also_over_the_line_with_the_cursor(field, fake_display):
    l, now, arrow = field
    l.braille.connect(fake_display)
    l._last_element, l._line = dict(SPIN), ("5", 0)
    l._line_to_braille()
    assert l.braille.with_cursor()
    before = fake_display.line
    arrow(UP, SPIN, {**SPIN, "valore": "6"}, "6")
    assert l._line == ("6", 0)
    assert fake_display.line != before and l.braille.with_cursor()


def test_a_java_spin_box_shows_the_element_on_the_bar(field, monkeypatch):
    l, now, arrow = field
    shown = []
    monkeypatch.setattr(l.module, "follows_bar_cursor", lambda d: False)
    monkeypatch.setattr(l, "_element_to_braille", lambda d, **k: shown.append(d["valore"]))
    l._line = ("5", 0)
    arrow(UP, SPIN, {**SPIN, "valore": "6"}, "")
    assert shown == ["6"] and l._line is None


# --- what the programs do by themselves -----------------------------------------------------------------------

def test_the_notice_of_a_module_goes_on_the_bar_too(fake_reader, monkeypatch):
    l, shown = fake_reader, []
    notices = ["Copy finished", "TeraCopy closed"]
    l.app_modules.app_modules = [SimpleNamespace(name="teracopy", watch=lambda now: notices)]
    monkeypatch.setattr(l.braille, "message", lambda text, now, duration=None: shown.append(text))
    l._watch_at = 0.0
    l._watch_turn(time.perf_counter() + 100)
    assert l.voice.spoken == ["Copy finished", "TeraCopy closed"]
    assert shown == ["Copy finished, TeraCopy closed"]   # one notice: a second one would cover the first


# --- the selection -------------------------------------------------------------------------------------------

@pytest.fixture
def windows_events(monkeypatch):
    """grillo.events (the Windows one, whatever the platform) on a fake text: ranges are the selected pieces."""
    from grillo import events

    ranges: list[str] = []
    zone = SimpleNamespace(GetElement=lambda i: SimpleNamespace(GetText=lambda n: ranges[i][:n]))
    pattern = SimpleNamespace(GetSelection=lambda: SimpleNamespace(Length=len(ranges), GetElement=zone.GetElement))
    el = SimpleNamespace(GetCurrentPattern=lambda pid: SimpleNamespace(QueryInterface=lambda ui: pattern),
                         CurrentControlType=50030)
    client = SimpleNamespace(IUIAutomationTextPattern=object())
    monkeypatch.setitem(sys.modules, "comtypes", SimpleNamespace(gen=SimpleNamespace(UIAutomationClient=client)))
    monkeypatch.setitem(sys.modules, "comtypes.gen", SimpleNamespace(UIAutomationClient=client))
    monkeypatch.setitem(sys.modules, "comtypes.gen.UIAutomationClient", client)
    monkeypatch.setattr(events, "_col_focus", lambda: el)
    return events, ranges


@pytest.mark.parametrize("pieces, text", [
    ([" "], " "), (["word "], "word "), (["line\r\n"], "line\r\n"), (["x" * 5000], "x" * 5000),
    ([], ""), ([""], ""), (["", ""], ""), (["a", "b"], "a b")])
def test_the_selection_is_given_as_it_is(windows_events, pieces, text):
    events, ranges = windows_events
    ranges[:] = pieces
    assert events.selection() == text


def test_a_huge_selection_has_a_limit(windows_events):
    events, ranges = windows_events
    ranges[:] = ["x" * (events.SELECTION_MAX + 1)]
    assert len(events.selection()) == events.SELECTION_MAX


def test_spaces_and_line_breaks_in_the_selection_are_said(language, reader):
    change = reader.selection_change

    def selected(text):
        return _("selected {text}").format(text=text)
    assert change("one", "one ", True) == selected(_("space"))
    assert change("", " ", True) == selected(_("space"))
    assert change("one", "one two ", True) == selected("two")
    assert change("one", "one\r\n\r\n", True) == selected(_("new line"))
    assert change("", "\t", True) not in (selected("\t"), selected(""))
    assert change("", "    ", True) == ngettext("{n} character selected", "{n} characters selected", 4).format(n=4)
    long = "x" * 5000
    assert change(long, long + "\r\nnew line of text", True) == selected("new line of text")


def test_reading_the_selection_says_at_most_the_start_of_a_long_one(language, fake_reader, reader, monkeypatch):
    l, now = fake_reader, [" "]
    l._last_element = dict(WRAPPED)
    monkeypatch.setattr(l.module, "selection", lambda d: now[0])
    l.read_selection()
    assert l.voice.spoken[-1] == _("selected {text}").format(text=_("space"))
    now[0] = "two words\r\n"
    l.read_selection()
    assert l.voice.spoken[-1] == _("Selected: {text}").format(text="two words")
    now[0] = "x" * 5000
    l.read_selection()
    assert l.voice.spoken[-1] == _("Selected: {text}").format(text="x" * reader.READ_SELECTION)
    now[0] = ""
    l.read_selection()
    assert l.voice.spoken[-1] == _("No selection")


# --- list items read from the pixels ---------------------------------------------------------------------------

@pytest.fixture
def pixels(monkeypatch):
    """grillo.events with a fake OCR and clock: text is what the screen shows, asked the engines used."""
    from grillo import events, ocr

    state = SimpleNamespace(text="", now=100.0, asked=[], item={"rect": (0, 0, 200, 20), "pid": 1, "rid": (1, 2)})

    def read(rect, engine=None):
        state.asked.append(engine)
        return [(state.text, rect)] if state.text else []
    monkeypatch.setattr(ocr, "read", read)
    monkeypatch.setattr(events, "_pixel_items", {})
    monkeypatch.setattr(events, "time", SimpleNamespace(monotonic=lambda: state.now))
    return events, state


def test_an_item_not_painted_yet_is_read_again_soon(pixels):
    events, state = pixels
    assert events._item_from_pixels(state.item) == ""
    state.text, state.now = "Copy", 100.5
    assert events._item_from_pixels(state.item) == ""        # the questions of one focus: a single OCR
    state.now = 101.5
    assert events._item_from_pixels(state.item) == "Copy"
    state.now = 120.0
    assert events._item_from_pixels(state.item) == "Copy"
    assert state.asked == ["windows", "windows"]            # the slow engine could outlast FOCUS_WAIT


def test_the_secure_copy_never_uses_ocr(pixels, monkeypatch):
    from grillo import secure_mode

    events, state = pixels
    state.text = "Yes"
    monkeypatch.setattr(secure_mode, "ACTIVE", True)
    assert events._item_from_pixels(state.item) == "" and state.asked == []
