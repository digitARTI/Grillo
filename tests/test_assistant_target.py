# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What the assistant does lands where it was meant: the text in the field that was clicked, a confirmed click in the
window that was shown, a message to who was said. The real click and the real Brain on a fake window: nothing touches
the desktop."""

import json
from types import SimpleNamespace

import pytest

from conftest import import_or_skip

screen = import_or_skip("grillo.screen")
tools = import_or_skip("grillo.tools")
llm = import_or_skip("grillo.llm")
page = import_or_skip("grillo.page")

FIELD, BUTTON, LABEL = "campo di testo", "pulsante", "scritta"


class Thing:
    """An element of the fake window. within: the one that contains it."""

    def __init__(self, kind, name, top, value="", state="", within=None, left=10):
        self.kind, self.name, self.rect = kind, name, (left, top, left + 200, top + 20)
        self.value, self.state, self.within = value, state, within


class Window:
    def __init__(self, *things):
        self.things, self.focus, self.title, self.hwnd = list(things), None, "Posta", 7
        self.front = 7  # the window in front
        self.dialog = False  # a dialog of the window is in front of it
        self.typed, self.pressed = [], []
        self.on_click = lambda thing: None  # what the program does at a click
        self.reply, self.asked, self.meanwhile = True, [], lambda: None

    def number(self, thing):
        return screen._number((self.hwnd, thing.kind, thing.name, thing.rect))

    def control(self, thing):
        return screen.Control(self.number(thing), thing.kind, thing.name, thing.rect, thing, thing.state)

    def label(self):
        if self.focus is None:
            return ""
        text = f"{screen.kind_name(self.focus.kind)} «{self.focus.name}»"
        return text + (f" containing «{self.focus.value}»" if self.focus.value else "")


@pytest.fixture
def show(monkeypatch):
    """show(things...): the window; ask(calls...) of what it gives: one reply of the model for each argument."""
    w = Window()

    def capture(hwnd=None):
        snap = screen.Snapshot(w.hwnd, w.title, (0, 0, 800, 600), [w.control(t) for t in w.things], w.label(),
                               at=screen.time.monotonic())
        screen.last = snap
        return snap

    def click(control):
        thing = control.element
        if thing in w.things or thing is None:
            w.pressed.append(control.name)
            w.on_click(thing)
        return "uia"  # as when a press is not answered: it cannot be known that it did nothing

    def holds(outer, inner):
        while inner is not None and inner is not outer:
            inner = inner.within
        return inner is not None and outer is not None

    def write(text):
        w.typed.append((w.focus.name if w.focus else None, text))
        return "Written"

    for name, fn in {"foreground": lambda: w.front, "title": lambda h: w.title, "exists": lambda h: True,
                     "is_dialog": lambda h: False, "class_name": lambda h: "", "pid": lambda h: 0}.items():
        monkeypatch.setattr(screen.desktop, name, fn)
    monkeypatch.setattr(screen.desktop, "dialog_over", lambda h: w.dialog, raising=False)
    monkeypatch.setattr(screen.desktop, "blocked", lambda h: w.dialog, raising=False)
    monkeypatch.setattr(screen, "bring_to_front", lambda h: setattr(w, "front", h))
    monkeypatch.setattr(tools, "bring_to_front", lambda h: setattr(w, "front", h))
    monkeypatch.setattr(screen, "capture", capture)
    monkeypatch.setattr(screen, "observe", lambda before, wait: capture())
    monkeypatch.setattr(screen, "last", None)
    monkeypatch.setattr(screen, "_click", click)
    monkeypatch.setattr(screen, "focused_label", w.label)
    monkeypatch.setattr(screen, "focused_control", lambda: w.control(w.focus) if w.focus else None, raising=False)
    monkeypatch.setattr(screen, "_holds", holds, raising=False)
    monkeypatch.setattr(screen, "_value", lambda c: c.element.value, raising=False)
    monkeypatch.setattr(screen.command_gate, "input_allowed", lambda: True)
    monkeypatch.setattr(page, "resolve", lambda n: None)
    monkeypatch.setattr(tools, "_place", lambda h: ("mail", ""))
    monkeypatch.setitem(tools.TOOLS, "write_text", {**tools.TOOLS["write_text"], "fn": write, "rischioso": False})
    monkeypatch.setitem(tools.TOOLS, "press_keys", {**tools.TOOLS["press_keys"], "fn": lambda keys: write(keys)})
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    monkeypatch.setattr(llm.provider, "arguments", lambda *a: {})
    monkeypatch.setattr(llm.Brain, "_where", lambda self: "")
    tools.forget_typed()

    def confirm(text):
        w.asked.append(text)
        w.meanwhile()
        return w.reply

    def ask(*replies, answer="Fatto."):
        brain = llm.Brain(None, confirm=confirm, on_tool=lambda name: None)
        out = [llm._Reply("", "", [{"id": f"{i}.{j}", "type": "function",
                                    "function": {"name": n, "arguments": json.dumps(a)}}
                                   for j, (n, a) in enumerate(calls)], "tool_calls") for i, calls in enumerate(replies)]
        out = iter([*out, llm._Reply(answer, "", [], "stop")])
        monkeypatch.setattr(brain, "_complete", lambda gen, **kw: next(out))
        said = brain.ask("fallo")
        return said, [m["content"] for m in brain._history if m["role"] == "tool"]

    def build(*things):
        w.things = list(things)
        w.ask = ask
        capture()
        return w

    yield build
    tools.forget_typed()


def click(w, thing):
    return "click", {"number": w.number(thing)}


WRITE = ("write_text", {"text": "Bella giornata"})
ENTER = ("press_keys", {"keys": "enter"})


def notes():
    private, comment = Thing(FIELD, "Appunti privati", 100, "segreto"), Thing(FIELD, "Commento", 200)
    return private, comment, Thing(BUTTON, "Aggiorna", 300)


# --- the text goes in the field that was clicked --------------------------------------------

def test_a_field_that_is_gone_receives_nothing_and_neither_does_another(show):
    private, comment, button = notes()
    w = show(private, comment, button)
    w.focus = private
    click_it = click(w, comment)
    w.things.remove(comment)  # after the reading, before the click: the reading still counts for a second
    said, results = w.ask([click_it, WRITE])
    assert w.typed == []
    assert not results[1].startswith("Written")
    assert "Commento" in said  # the person hears it, whatever the model says


def test_a_text_left_out_after_a_click_that_failed_is_said_to_the_person(show):
    private, comment, button = notes()
    w = show(private, comment, button)
    w.focus = private
    said, results = w.ask([("click", {"number": 987654}), WRITE])
    assert w.typed == [] and results[1].startswith("Not done")
    assert said == "Non ho scritto: il clic di prima non aveva funzionato. Fatto."


def test_after_a_no_the_person_knows_already(show):
    to, body, send = mail()
    w = show(to, body, send)
    w.reply = False
    said, __ = w.ask([click(w, send), WRITE])
    assert w.typed == [] and said == "Fatto."


def test_a_click_that_puts_the_cursor_elsewhere_writes_nothing(show):
    private, comment, button = notes()
    w = show(private, comment, button)
    w.focus = button
    w.on_click = lambda thing: setattr(w, "focus", private)
    __, results = w.ask([click(w, comment), WRITE])
    assert w.typed == [] and results[1].startswith(("Error", "Not done"))
    assert "Appunti privati" in results[0] + results[1]


def test_the_cursor_that_leaves_just_before_the_writing(show):
    """Two fields without a name: to the eye of the label nothing changed."""
    one, two = Thing(FIELD, screen._NO_NAME, 100), Thing(FIELD, screen._NO_NAME, 200)
    w = show(one, two, Thing(BUTTON, "Aggiorna", 300))
    w.on_click = lambda thing: setattr(w, "focus", thing)
    calls = [click(w, two)]
    complete = []

    def later(name):  # the last thing before the writing: something moves the cursor
        complete.append(name)

    w.ask(calls, [WRITE])
    assert w.typed == [(screen._NO_NAME, "Bella giornata")]
    w.typed.clear()
    look = llm.Brain._look

    def moved(self):
        w.focus = one
        return look(self)

    with pytest.MonkeyPatch.context() as m:
        m.setattr(llm.Brain, "_look", moved)
        m.setattr(llm.time, "monotonic", lambda real=llm.time.monotonic, n=[0]: n.__setitem__(0, n[0] + 5) or real() + n[0])
        w.ask(calls, [WRITE])
    assert w.typed == []


def test_enter_after_the_click_does_not_go_to_another_field(show):
    private, comment, button = notes()
    w = show(private, comment, button)
    w.focus = private
    w.on_click = lambda thing: w.things.append(Thing(LABEL, "Ore 10:32", 400))  # something changes, not the focus
    w.ask([click(w, comment), ENTER])
    assert w.typed == []


def test_once_told_the_model_can_choose_to_write_there(show):
    private, comment, button = notes()
    w = show(private, comment, button)
    w.on_click = lambda thing: setattr(w, "focus", private)
    said, __ = w.ask([click(w, comment), WRITE], [WRITE], answer="Ho scritto negli appunti.")
    assert w.typed == [("Appunti privati", "Bella giornata")]
    assert said == "Ho scritto negli appunti."  # done in the end: nothing to add


# What may be written: one step, no needless stop.

def ok(w, thing):
    said, results = w.ask([click(w, thing), WRITE])
    assert len(w.typed) == 1, results
    assert said == "Fatto."
    return w.typed[0][0]


def test_the_field_that_was_clicked_receives_the_text(show):
    private, comment, button = notes()
    w = show(private, comment, button)
    w.on_click = lambda thing: setattr(w, "focus", thing)
    assert ok(w, comment) == "Commento"


def test_the_field_already_active_receives_the_text(show):
    private, comment, button = notes()
    w = show(private, comment, button)
    w.focus = comment
    w.on_click = lambda thing: w.things.append(Thing(LABEL, "Ore 10:32", 400))
    assert ok(w, comment) == "Commento"


def test_an_editor_whose_active_element_is_inside(show):
    editor = Thing(FIELD, "Corpo del messaggio", 100)
    inner = Thing(FIELD, "paragrafo", 105, within=editor)
    w = show(editor, Thing(BUTTON, "Invia", 300))
    w.on_click = lambda thing: setattr(w, "focus", inner)
    assert ok(w, editor) == "paragrafo"


def test_a_link_inside_the_editor_leaves_the_editor_active(show):
    editor = Thing(FIELD, "Corpo del messaggio", 100)
    link = Thing("link", "Contatti", 105, within=editor)
    w = show(editor, link)
    w.on_click = lambda thing: setattr(w, "focus", editor)
    assert ok(w, link) == "Corpo del messaggio"


def test_a_label_gives_the_cursor_to_its_field(show):
    private, comment, button = notes()
    label = Thing(LABEL, "Commento", 180)
    w = show(private, comment, label, button)
    w.on_click = lambda thing: setattr(w, "focus", comment)
    assert ok(w, label) == "Commento"


@pytest.mark.parametrize("kind", [FIELD, BUTTON])
def test_a_search_box_that_opens_another_field(show, kind):
    box, real = Thing(kind, "Cerca", 10), Thing(FIELD, "Cerca nel sito", 60)
    w = show(box, Thing(FIELD, "Commento", 200))

    def opens(thing):
        w.things.append(real)
        w.focus = real

    w.on_click = opens
    assert ok(w, box) == "Cerca nel sito"


@pytest.mark.parametrize("placed", [True, False])
def test_a_field_that_the_page_makes_again_when_it_is_clicked(show, placed):
    old, new = Thing(FIELD, "Commento", 100), Thing(FIELD, "Commento", 100)
    w = show(old, Thing(FIELD, "Appunti privati", 200))
    if not placed:  # as the fields read with read_page
        control = w.control
        w.control = lambda t: screen.Control(0, t.kind, t.name, (0, 0, 0, 0), t) if t is old else control(t)
        n = screen._number((7, FIELD, "Commento", (0, 0, 0, 0)))
        screen._by_number, kept = lambda _n: ("Posta", w.control(old), ""), screen._by_number
    else:
        n, kept = w.number(old), screen._by_number

    def again(thing):
        w.things[0] = w.focus = new

    w.on_click = again
    try:
        w.ask([("click", {"number": n}), WRITE])
    finally:
        screen._by_number = kept
    assert w.typed == [("Commento", "Bella giornata")]


def test_a_button_that_opens_a_new_field(show):
    answer, field = Thing(BUTTON, "Rispondi", 10), Thing(FIELD, "Corpo del messaggio", 60)
    w = show(answer, Thing(FIELD, "Cerca", 200))

    def opens(thing):
        w.things.append(field)
        w.focus = field

    w.on_click = opens
    assert ok(w, answer) == "Corpo del messaggio"


def test_bold_leaves_the_cursor_where_it_was(show):
    editor, bold = Thing(FIELD, "Documento", 100), Thing(BUTTON, "Grassetto", 10, state="not checked")
    w = show(editor, bold)
    w.focus = editor
    screen.capture()
    w.on_click = lambda thing: setattr(bold, "state", "checked")
    assert ok(w, bold) == "Documento"


def test_a_check_box_that_took_the_cursor_receives_no_text(show):
    """The spaces of the text would tick it and untick it."""
    editor, copies = Thing(FIELD, "Documento", 100), Thing("casella", "Copia a me", 10, state="not checked")
    w = show(editor, copies)
    w.focus = editor
    screen.capture()
    w.on_click = lambda thing: setattr(w, "focus", thing)
    w.ask([click(w, copies), WRITE])
    assert w.typed == []


# What must not: a button whose click left the cursor in a field that was already there.

@pytest.mark.parametrize("moves", [True, False])
def test_a_button_does_not_send_the_text_to_a_field_that_was_there(show, moves):
    private, comment, button = notes()
    w = show(private, comment, button)
    w.focus = comment if moves else private

    def something(thing):
        w.focus = private
        w.things.append(Thing(LABEL, "Ore 10:32", 400))

    w.on_click = something
    w.ask([click(w, button), WRITE])
    assert w.typed == []


def test_in_a_window_read_from_the_pixels_the_text_goes_at_the_second_try(show):
    """A remote desktop: the cursor cannot be known. It costs a step, it is not refused for good."""
    name = Thing(LABEL, "Nome", 100)
    w = show(name, Thing(LABEL, "Cognome", 200))
    control = w.control
    w.control = lambda t: screen.Control(control(t).id, t.kind, t.name, t.rect, None)
    w.on_click = lambda thing: w.things.append(Thing(LABEL, "|", 100))
    w.focus = Thing("elemento", "Desktop remoto", 0)
    screen.capture()
    said, results = w.ask([click(w, name), WRITE], [WRITE])
    assert "without clicking again" in results[1] and len(w.typed) == 1 and said == "Fatto."


def test_two_fields_with_the_same_name_are_not_one(show):
    one, two = Thing(FIELD, "Commento", 100), Thing(FIELD, "Commento", 200)
    w = show(one, two, Thing(BUTTON, "Aggiorna", 300))
    w.on_click = lambda thing: setattr(w, "focus", one)
    w.ask([click(w, two), WRITE])
    assert w.typed == []


# --- after the yes ----------------------------------------------------------------------------

def mail():
    to, body = Thing(FIELD, "Destinatario", 100, "anna@esempio.invalid"), Thing(FIELD, "Messaggio", 200, "ciao")
    return to, body, Thing(BUTTON, "Invia", 300)


def test_a_yes_does_not_send_to_someone_else(show):
    to, body, send = mail()
    w = show(to, body, send)
    w.meanwhile = lambda: setattr(to, "value", "altri@esempio.invalid")
    said, results = w.ask([click(w, send)])
    assert w.pressed == []
    assert results[0].startswith("Error") and "during the confirmation" in results[0]
    assert "esempio" not in results[0]
    assert "confermato" in said and said.endswith("Fatto.")


@pytest.mark.parametrize("name", ["Destinatario", "A", "A:", "To", "Destinatari", "To recipients"])
def test_the_question_says_who_receives_it(show, name):
    to, body, send = mail()
    to.name = name
    w = show(to, body, send)
    w.ask([click(w, send)])
    assert w.pressed == ["Invia"]
    assert "anna@esempio.invalid" in w.asked[0] and name.strip(":") in w.asked[0]


def test_the_copies_are_said_too_and_many_recipients_are_counted(show):
    to, body, send = mail()
    copy = Thing(FIELD, "Ccn", 130, "capo@esempio.invalid")
    to.value = "; ".join(f"persona{i}@esempio.invalid" for i in range(20))
    w = show(to, copy, body, send)
    w.ask([click(w, send)])
    assert "Ccn: capo@esempio.invalid" in w.asked[0] and "persona0@" in w.asked[0] and "persona19@" not in w.asked[0]
    assert "17" in w.asked[0]


@pytest.mark.parametrize("empty", [True, False])
def test_without_a_readable_recipient_it_asks_as_before(show, empty):
    to, body, send = mail()
    to.value = ""
    w = show(*([to] if empty else []), body, send)
    w.ask([click(w, send)])
    assert w.pressed == ["Invia"]
    assert w.asked == [screen._('Click {control} in "{window}"').format(control="pulsante «Invia»", window="Posta")]


def test_a_button_that_does_not_send_does_not_name_anyone(show):
    to, body, __ = mail()
    delete = Thing(BUTTON, "Elimina", 300)
    w = show(to, body, delete)
    w.ask([click(w, delete)])
    assert w.pressed == ["Elimina"] and "anna" not in w.asked[0]


def test_the_shortcut_that_sends_says_and_checks_the_recipient_too(show):
    to, body, send = mail()
    w = show(to, body, send)
    w.focus = body
    keys = ("press_keys", {"keys": "ctrl+enter"})
    w.ask([keys])
    assert "anna@esempio.invalid" in w.asked[0] and len(w.typed) == 1
    w.meanwhile = lambda: setattr(to, "value", "altri@esempio.invalid")
    w.ask([keys])
    assert len(w.typed) == 1


def test_a_dialog_opened_meanwhile_stops_the_click_behind_it(show):
    to, body, send = mail()
    w = show(to, body, send)

    def opens():
        w.dialog, w.front = True, 8

    w.meanwhile = opens
    said, results = w.ask([click(w, send)])
    assert w.pressed == [] and results[0].startswith("Error") and "dialog" in results[0]
    assert w.front == 8  # it stays in front: the person has to answer it
    assert "confermato" in said and "dialogo" in said


def test_a_dialog_does_not_stop_what_has_nothing_to_do_with_the_window(show, monkeypatch):
    w, done = show(*mail()), []
    monkeypatch.setitem(tools.TOOLS, "open_web", {**tools.TOOLS["open_web"], "rischioso": True,
                                                  "fn": lambda address: done.append(address) or "Opened"})
    monkeypatch.setattr(llm, "_WATCH", {})
    w.meanwhile = lambda: setattr(w, "dialog", True)
    w.ask([("open_web", {"address": "https://esempio.invalid"})])
    assert done == ["https://esempio.invalid"]


def test_a_click_on_a_window_stopped_by_its_dialog_is_not_called_done(show):
    __, body, ___ = mail()
    refresh = Thing(BUTTON, "Aggiorna", 300)
    w = show(body, refresh)
    w.dialog = True
    __, results = w.ask([click(w, refresh)])
    assert w.pressed == [] and results[0].startswith("Error") and "Clicked" not in results[0]


def test_an_active_field_that_cannot_be_known_receives_no_confirmed_enter(show, monkeypatch):
    to, body, send = mail()
    w = show(to, body, send)
    monkeypatch.setitem(tools.TOOLS, "press_keys", {**tools.TOOLS["press_keys"], "rischioso": True})
    w.focus = body
    w.meanwhile = lambda: setattr(w, "focus", None)
    said, results = w.ask([ENTER])
    assert w.typed == [] and results[0].startswith("Error")
    assert said != "Fatto."


def test_an_active_field_unknown_from_the_start_is_not_asked_about(show, monkeypatch):
    to, body, send = mail()
    w = show(to, body, send)
    monkeypatch.setitem(tools.TOOLS, "press_keys", {**tools.TOOLS["press_keys"], "rischioso": True})
    said, results = w.ask([ENTER])
    assert w.typed == [] and w.asked == [] and results[0].startswith("Error")
    assert said != "Fatto."
    w.ask([("press_keys", {"keys": "alt+f4"})])  # it acts on the window, not on a field
    assert len(w.typed) == 1


def test_the_recipient_never_reaches_the_log(show, caplog, monkeypatch):
    from grillo import private_log

    to, body, send = mail()
    w = show(to, body, send)
    monkeypatch.setattr(private_log, "said", lambda text, *a: "…")
    with caplog.at_level("DEBUG"):
        w.ask([click(w, send)])
    assert "anna@" not in caplog.text


# --- the pieces, on each system ---------------------------------------------------------------

def test_the_mac_asks_the_app_in_front_for_the_focus(monkeypatch):
    """On oldshark the system-wide question is never answered, while each app answers for itself."""
    ax = import_or_skip("grillo.mac.ax")
    field = SimpleNamespace(AXRole="AXTextField", AXTitle="Messaggio", AXValue="ciao")
    app = SimpleNamespace(AXFocusedUIElement=field)

    def answer(el, name):
        if el == "system":
            raise ax.Hung(name)
        return getattr(el, name, None)

    monkeypatch.setattr(ax.AS, "AXUIElementCreateSystemWide", lambda: "system")
    monkeypatch.setattr(ax, "attr", lambda el, name: None if el == "system" else getattr(el, name, None))
    monkeypatch.setattr(ax, "answer", answer)
    monkeypatch.setattr(ax, "attrs", lambda el, names, strict=False: [getattr(el, n, None) for n in names])
    monkeypatch.setattr(ax, "focused_pid", lambda: 42)
    monkeypatch.setattr(ax, "app", lambda pid: app)
    assert ax.focused() == ("campo di testo", "Messaggio", "ciao")
    app.AXFocusedUIElement, app.AXFocusedWindow = None, SimpleNamespace(AXFocusedUIElement=field)
    assert ax.focused() == ("campo di testo", "Messaggio", "ciao")
    app.AXFocusedWindow = None
    assert ax.focused() is None


@pytest.mark.parametrize("front, over", [
    (dict(AXRole="AXSheet"), True), (dict(AXRole="AXWindow", AXModal=True), True),
    (dict(AXRole="AXWindow", AXSubrole="AXDialog"), True), (dict(AXRole="AXWindow", AXSubrole="AXStandardWindow"), False)])
def test_a_dialog_over_a_mac_window(monkeypatch, front, over):
    ax = import_or_skip("grillo.mac.ax")
    window = SimpleNamespace(AXRole="AXWindow", AXChildren=[])
    dialog = SimpleNamespace(**front, AXParent=window)
    app = SimpleNamespace(AXFocusedWindow=dialog)
    monkeypatch.setattr(ax, "attr", lambda el, name: getattr(el, name, None))
    monkeypatch.setattr(ax, "same", lambda a, b: a is b)
    monkeypatch.setattr(ax, "app", lambda pid: app)
    monkeypatch.setitem(ax._windows, 7, (42, window))
    assert ax.dialog_over(7) is over
    app.AXFocusedWindow = window
    assert not ax.dialog_over(7)
