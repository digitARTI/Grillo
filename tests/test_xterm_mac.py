# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What is typed in the terminal of VS Code is in its field, a password too: on the Mac nothing that reads an element
gives it. The system is a fake one that answers as the real one; the letters are made up."""

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "darwin":
    pytest.skip("macOS only", allow_module_level=True)

from grillo import diagnosis, reader, screen, xterm
from grillo.mac import ax, events, watch

TYPED = "pkz"


class El:
    def __init__(self, role, css=None, children=(), **more):
        self.given = {"AXRole": role, "AXChildren": list(children), "AXTitle": "Terminal 1", **more}
        if css is not None:
            self.given["AXDOMClassList"] = css


def field(css=(xterm.CLASS,), role="AXTextField"):
    return El(role, list(css), AXValue=TYPED, AXSelectedText=TYPED, AXNumberOfCharacters=3, AXSelectedTextRange="range")


@pytest.fixture
def apple(monkeypatch):
    """The questions of the system; a.silent: how many of those for the classes get no answer."""
    a = SimpleNamespace(silent=0, asked=[], error=ax.CANNOT_COMPLETE)
    missing = object()

    def one(el, name, _):
        return (0, el.given[name]) if el.given.get(name) is not None else (-25212, None)

    def many(el, names, _options, _):
        a.asked.append(list(names))
        if "AXDOMClassList" in names and a.silent:
            a.silent -= 1
            return a.error, None
        return 0, [el.given.get(n) if el.given.get(n) is not None else missing for n in names]

    def parameter(el, name, arg, _):
        return 0, TYPED if name == "AXStringForRange" else 0

    monkeypatch.setattr(ax.AS, "AXUIElementCopyAttributeValue", one)
    monkeypatch.setattr(ax.AS, "AXUIElementCopyMultipleAttributeValues", many)
    monkeypatch.setattr(ax.AS, "AXUIElementCopyParameterizedAttributeValue", parameter)
    monkeypatch.setattr(ax, "_is_error", lambda v: v is missing)
    monkeypatch.setattr(ax, "_error", lambda v: 0)
    monkeypatch.setattr(ax, "text_range", lambda v: (0, 3) if v == "range" else None)
    monkeypatch.setattr(ax, "pid_of", lambda el: 5)
    monkeypatch.setattr(ax, "settable", lambda el, name: True)
    monkeypatch.setattr(ax, "attr_names", lambda el: [])
    monkeypatch.setattr(ax, "number", lambda pid, window: 1)
    monkeypatch.setattr(ax, "_key_fields", type(ax._key_fields)())
    return a


QUESTIONS = {
    "attr": lambda el: ax.attr(el, "AXValue"),
    "answer": lambda el: ax.answer(el, "AXValue"),
    "attrs": lambda el: ax.attrs(el, ["AXRole", "AXValue"]),
    "attrs without the role": lambda el: ax.attrs(el, ["AXValue", "AXTitle"], strict=True),
    "_look": lambda el: ax._look(el, ["AXRole", "AXValue"]),
    "the selection": lambda el: ax.attr(el, "AXSelectedText"),
    "a part": lambda el: ax.param(el, "AXStringForRange", "1"),
}


@pytest.mark.parametrize("question", QUESTIONS)
@pytest.mark.parametrize("role", ["AXTextField", "AXTextArea"])
def test_no_question_gives_what_is_typed(apple, question, role):
    ask = QUESTIONS[question]
    assert TYPED in repr(ask(field(css=["inputarea"], role=role)))        # the editor, any other field
    assert TYPED not in repr(ask(field(role=role)))


@pytest.mark.parametrize("error", [ax.CANNOT_COMPLETE, ax.INVALID_ELEMENT])
def test_a_program_that_does_not_answer_gives_nothing(apple, error):
    apple.silent, apple.error = 1, error
    el = field(css=["inputarea"])
    assert ax.attr(el, "AXValue") == "" and ax.attr(el, "AXValue") == TYPED


def test_a_field_met_once_is_not_asked_again(apple):
    el = field()
    assert ax.holds_keys(el) is True
    apple.silent = 9
    assert ax.holds_keys(el, "AXTextField") is True and ax.attr(el, "AXValue") == ""


def test_a_program_without_classes_is_as_before(apple):
    assert ax.attr(El("AXTextField", AXValue="Roma"), "AXValue") == "Roma"
    assert ax.attr(El("AXStaticText", AXValue="Roma"), "AXValue") == "Roma"


# --- the roads, one by one ---------------------------------------------------------------------

def test_object_navigation(apple):
    d = events.describe(field())
    assert TYPED not in repr(d) and TYPED not in reader.phrase(d)
    assert TYPED in reader.phrase(events.describe(field(css=["inputarea"])))


def test_reading_the_window(apple, monkeypatch):
    monkeypatch.setattr(reader.events, "descendants", lambda window: [events.describe(field())])
    assert reader._window_phrases(1) and TYPED not in repr(reader._window_phrases(1))


def test_the_assistant_and_the_field_with_the_focus(apple, monkeypatch):
    monkeypatch.setattr(ax, "focused_element", field)
    label = screen.focused_label()
    assert "Terminal 1" in label and TYPED not in label
    monkeypatch.setattr(ax, "focused_element", lambda: field(css=["inputarea"]))
    assert TYPED in screen.focused_label()


def test_the_assistant_and_the_value_of_a_field(apple):
    assert screen._value(SimpleNamespace(element=field())) == ""
    assert screen._value(SimpleNamespace(element=field(css=["inputarea"]))) == TYPED


@pytest.mark.parametrize("ask", [
    events._selection_here, lambda: events._text_at_cursor_here(events.LINE), events._line_and_position_here,
    events._line_with_selection_here, events._from_cursor_here, events._document_text_here])
def test_the_text_with_the_focus(apple, monkeypatch, ask):
    monkeypatch.setattr(events, "_focused", field)
    assert TYPED not in repr(ask())


def test_what_is_watched(apple):
    assert watch._text(*ax.attrs(field(), watch._TEXTS, strict=True)) == "Terminal 1"


def test_the_report_of_a_problem(apple):
    for texts in (False, True):
        assert TYPED not in diagnosis.element_line(events.describe(field()), reader, texts)


@pytest.mark.parametrize("browser", [False, True])
def test_the_focus(apple, monkeypatch, browser):
    from grillo.mac.web import AxEngine

    monkeypatch.setattr(events.programs, "name", lambda pid: next(iter(AxEngine.browsers)) if browser else "electron")
    monkeypatch.setattr(events, "web_place", lambda el: "")
    monkeypatch.setattr(events.java, "focused", lambda el, d: d)
    el = field()
    monkeypatch.setattr(events, "_focused", lambda: el)
    d = events._focus_now_here()
    assert d["classe"] == xterm.CLASS and TYPED not in repr(d) and not d.get("in_arrivo")
    el = field(css=["inputarea"])
    assert events._focus_now_here()["classe"] == "AXTextField"
    apple.silent = 9                       # not known yet: as a terminal, and looked at again
    d = events._focus_now_here()
    assert d["classe"] == xterm.CLASS and d["in_arrivo"] and TYPED not in repr(d)


def test_a_generic_error_gives_nothing(apple):
    """-25200 for the whole question is not an answer."""
    apple.silent, apple.error = 1, -25200
    assert ax.attr(field(), "AXValue") == ""


@pytest.mark.parametrize("error", [-25205, -25208, -25212])
def test_a_program_that_has_no_classes_keeps_its_fields(apple, error):
    apple.silent, apple.error = 1, error
    assert ax.attr(El("AXTextField", AXValue="Roma"), "AXValue") == "Roma"


def test_the_role_is_asked_with_the_content(apple, monkeypatch):
    """One question for each text, not two: the rows of the terminal, the texts of a window, what is watched."""
    from grillo.mac import xterm as mac

    texts = [El("AXStaticText", AXValue="riga") for _ in range(60)]
    assert mac.Screen._text(El("AXGroup", children=texts)) == "riga" * 60
    assert len(apple.asked) == 60
    apple.asked.clear()
    monkeypatch.setattr(events, "_shown", lambda window: [(el, "AXStaticText") for el in texts])
    monkeypatch.setattr(events, "_ask", lambda fn, default=None, *more: fn())
    assert events.window_texts(1) and len(apple.asked) == min(60, events.PROGRESS_TEXTS)
    apple.asked.clear()
    assert ax.attrs(texts[0], watch._TEXTS, strict=True) == ["riga", "Terminal 1", None] and len(apple.asked) == 1


def test_nothing_is_said_of_what_the_terminal_holds(apple):
    """Not even that it is empty: it is not."""
    from grillo.i18n import _

    assert _("empty") not in reader.phrase(events.describe(field()))
    assert _("empty") in reader.phrase(events.describe(El("AXTextField", ["inputarea"], AXValue="")))


def test_in_doubt_the_card_says_so(apple):
    apple.silent = 9
    d = events.describe(field(css=["inputarea"]))
    assert d["in_arrivo"] and d["classe"] == xterm.CLASS and TYPED not in repr(d)
