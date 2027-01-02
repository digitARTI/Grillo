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
        self.unseen = []  # there, but out of the screen or not among the controls that the model reads
        self.whole = True  # all the window has been read
        self.on_click = lambda thing: None  # what the program does at a click
        self.shown, self.mute = [], False  # what it writes after a button or a key; mute: it writes nothing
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
        snap = screen.Snapshot(w.hwnd, w.title, (0, 0, 800, 600), [w.control(t) for t in w.things], w.label(), list(w.shown),
                               at=screen.time.monotonic())
        screen.last = snap
        return snap

    def click(control):
        thing = control.element
        if thing in w.things or thing is None:
            w.pressed.append(control.name)
            w.on_click(thing)
            react(control.kind == BUTTON)
        return "uia"  # as when a press is not answered: it cannot be known that it did nothing

    def holds(outer, inner):
        while inner is not None and inner is not outer:
            inner = inner.within
        return inner is not None and outer is not None

    def react(done):
        if done and not w.mute:
            w.shown.append(f"Fatto {len(w.shown) + 1}")

    def write(text):
        w.typed.append((w.focus.name if w.focus else None, text))
        return "Written"

    def press(keys):
        react(True)
        return write(keys)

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
    monkeypatch.setattr(screen, "_same", lambda a, b: a is b, raising=False)
    monkeypatch.setattr(screen, "_unseen", lambda c, before: c.element in w.unseen, raising=False)
    monkeypatch.setattr(screen, "_value", lambda c: c.element.value, raising=False)
    monkeypatch.setattr(screen, "_read_only", lambda c: c.element.state == "read only", raising=False)
    monkeypatch.setattr(screen, "_everything", lambda h: ([w.control(t) for t in w.things + w.unseen], w.whole),
                        raising=False)
    monkeypatch.setattr(screen.command_gate, "input_allowed", lambda: True)
    monkeypatch.setattr(page, "resolve", lambda n: None)
    monkeypatch.setattr(tools, "_place", lambda h: ("mail", ""))
    monkeypatch.setitem(tools.TOOLS, "write_text", {**tools.TOOLS["write_text"], "fn": write, "rischioso": False})
    monkeypatch.setitem(tools.TOOLS, "press_keys", {**tools.TOOLS["press_keys"], "fn": press})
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
        out = [llm._Reply(calls, "", [], "stop") if isinstance(calls, str) else
               llm._Reply("", "", [{"id": f"{i}.{j}", "type": "function",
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
    assert "Non ho scritto" not in said and said.endswith("Ho scritto negli appunti.")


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


# The cursor that has not moved did not go to a field "opened by the click", whatever the reading knew of it.

COMMENT = Thing(BUTTON, "Nuovo commento", 10)


@pytest.mark.parametrize("answers", [True, False])
def test_a_document_that_had_the_cursor_already_is_not_the_field_that_was_opened(show, answers):
    """Word: the reading does not list its editor among the controls."""
    w = show(COMMENT, Thing(FIELD, "Cerca", 200))
    w.focus = Thing(FIELD, "Relazione annuale", 60)
    screen.capture()
    if answers:
        w.on_click = lambda thing: w.things.append(Thing(LABEL, "Ore 10:32", 400))
    said, results = w.ask([click(w, COMMENT), WRITE])
    assert w.typed == [] and results[1].startswith(("Error", "Not done")) and said != "Fatto."


def test_a_field_out_of_the_screen_is_not_one_that_was_opened(show):
    w = show(COMMENT)
    old = Thing(FIELD, "Appunti privati", 5000)
    w.unseen = [old]
    w.on_click = lambda thing: setattr(w, "focus", old)
    w.ask([click(w, COMMENT), WRITE])
    assert w.typed == []


def test_a_field_known_to_the_reading_but_not_shown_is_not_one_that_was_opened(show):
    """A document, or a field beyond the controls that are kept."""
    w = show(COMMENT)
    old, capture = Thing(FIELD, "Relazione annuale", 60), screen.capture

    def with_fields(hwnd=None):
        snap = capture(hwnd)
        snap.fields = ["Relazione annuale"]
        return snap

    screen.capture = with_fields  # the fixture puts it back
    with_fields()
    w.on_click = lambda thing: setattr(w, "focus", old)
    w.ask([click(w, COMMENT), WRITE])
    assert w.typed == []


@pytest.mark.parametrize("kind", [LABEL, FIELD])
def test_a_name_inside_another_word_is_another_name(show, kind):
    name, surname = Thing(kind, "Nome", 100), Thing(FIELD, "Cognome", 100)
    w = show(name)
    w.on_click = lambda thing: (w.things.append(surname), setattr(w, "focus", surname))
    if kind == LABEL:
        w.things.append(surname)
        w.on_click = lambda thing: setattr(w, "focus", surname)
        screen.capture()
    w.ask([click(w, name), WRITE])
    assert w.typed == []


@pytest.mark.parametrize("moves", [False, True])
def test_a_label_whose_field_has_a_longer_name(show, moves):
    """If the cursor was in it already the click did not put it there: the label can be of something else."""
    field, other, label = Thing(FIELD, "Nome utente", 100), Thing(FIELD, "Oggetto", 200), Thing(LABEL, "Nome", 300)
    w = show(field, other, label)
    w.focus = other if moves else field
    w.on_click = lambda thing: (setattr(w, "focus", field), w.things.append(Thing(LABEL, "Ore 10:32", 400)))
    w.ask([click(w, label), WRITE])
    assert w.typed == ([("Nome utente", "Bella giornata")] if moves else [])


def test_a_label_gives_the_cursor_to_one_of_two_fields_with_its_name(show):
    one, two, label = Thing(FIELD, "Nota", 100), Thing(FIELD, "Nota", 200), Thing(LABEL, "Nota", 180)
    w = show(one, two, label)
    w.focus = one
    w.on_click = lambda thing: setattr(w, "focus", two)
    w.ask([click(w, label), WRITE])
    assert w.typed == [("Nota", "Bella giornata")]


def test_the_label_of_a_field_whose_twin_has_the_cursor(show):
    one, two, label = Thing(FIELD, "Nota", 100), Thing(FIELD, "Nota", 200), Thing(LABEL, "Nota", 180)
    w = show(one, two, label)
    w.focus = one
    w.on_click = lambda thing: w.things.append(Thing(LABEL, "Ore 10:32", 400))
    w.ask([click(w, label), WRITE])
    assert w.typed == []


# --- what the person is told ------------------------------------------------------------------

def risky_enter(monkeypatch):
    monkeypatch.setitem(tools.TOOLS, "press_keys", {**tools.TOOLS["press_keys"], "rischioso": True})


def test_what_was_sent_another_way_is_not_said_to_be_undone(show, monkeypatch):
    """Heard "I did not press the keys... Sent", a person sends it twice."""
    to, body, send = mail()
    w = show(to, body, send)
    risky_enter(monkeypatch)
    said, __ = w.ask([ENTER], [click(w, send)], answer="Inviato.")
    assert w.pressed == ["Invia"] and said == "Inviato."


def test_a_text_pasted_in_the_end_is_not_said_to_be_unwritten(show, monkeypatch):
    private, comment, button = notes()
    w = show(private, comment, button)
    monkeypatch.setitem(tools.TOOLS, "write_clipboard", {**tools.TOOLS["write_clipboard"], "rischioso": False,
                                                         "fn": lambda text, paste=False: w.typed.append(text) or "Pasted"})
    w.on_click = lambda thing: setattr(w, "focus", private)
    first = click(w, comment)

    said, __ = w.ask([first, WRITE], [first, ("write_clipboard", {**WRITE[1], "paste": True})])
    assert "Non ho scritto" in said and w.typed == []
    clicks = iter([lambda: setattr(w, "focus", private), lambda: setattr(w, "focus", comment)])
    w.on_click = lambda thing: next(clicks)()
    said, __ = w.ask([first, WRITE], [first, ("write_clipboard", {**WRITE[1], "paste": True})])
    assert w.typed == ["Bella giornata"] and said == "Fatto."


def test_another_click_that_works_does_not_hide_a_send_that_was_stopped(show):
    to, body, send = mail()
    cancel = Thing(BUTTON, "Annulla", 340)
    w = show(to, body, send, cancel)
    w.meanwhile = lambda: setattr(w, "dialog", True)

    def closes(thing):
        w.dialog = False

    w.on_click = closes
    stop = click(w, cancel)
    real = screen.desktop.blocked
    screen.desktop.blocked = lambda h: False
    try:
        said, __ = w.ask([click(w, send)], [stop])
    finally:
        screen.desktop.blocked = real
    assert w.pressed == ["Annulla"] and "Invia" in said and "confermato" in said
    assert "Non fatto" not in said and "Controlla il risultato" in said  # another way may have been found


def test_a_confirmed_action_that_failed_is_said(show):
    to, body, send = mail()
    w = show(to, body, send)
    screen._click, kept = lambda c: screen._GONE, screen._click
    try:
        said, results = w.ask([click(w, send)])
    finally:
        screen._click = kept
    assert results[0].startswith("Control [") and "Invia" in said and said != "Fatto."


def test_another_text_does_not_hide_the_one_that_was_refused(show):
    private, comment, button = notes()
    w = show(private, comment, button)
    clicks = iter([private, private])
    w.on_click = lambda thing: setattr(w, "focus", next(clicks))
    said, __ = w.ask([click(w, comment), WRITE], [click(w, private), ("write_text", {"text": "altro"})])
    assert w.typed == [("Appunti privati", "altro")]
    assert said == STOPPED + " Fatto."


STOPPED = "Un passaggio era stato fermato: controlla il risultato."


@pytest.fixture
def shell(monkeypatch):
    """shell(outcome): the confirmed command gives that text, or raises that error."""
    def give(outcome):
        def run(*a, **k):
            if isinstance(outcome, Exception):
                raise outcome
            return SimpleNamespace(stdout=outcome, stderr="", returncode=0)

        monkeypatch.setattr(tools.subprocess, "CREATE_NO_WINDOW", 0, raising=False)
        monkeypatch.setattr(tools.subprocess, "run", run)
        monkeypatch.setattr(tools, "off", lambda name: False)
    return give


RUN = ("run_powershell", {"command": "Clear-Log"})


@pytest.mark.parametrize("output", ["Error log cleared: 3 files removed", "No window was open", "Control [x] reset", ""])
def test_a_command_that_was_run_is_never_said_to_be_undone(show, shell, output):
    w = show(*notes())
    shell(output)
    said, results = w.ask([RUN, ("write_text", {"text": "ok"})])
    assert w.asked and said == "Fatto." and output in results[0]
    assert w.typed == [(None, "ok")]  # nor does it stop what follows


def test_a_command_not_finished_in_time_is_not_known(show, shell):
    w = show(*notes())
    shell(tools.subprocess.TimeoutExpired("powershell", 60))
    said, results = w.ask([RUN])
    assert "Non fatto" not in said and said.startswith("Non so se") and "Clear-Log" in said
    assert "may have been done" in results[0]


@pytest.mark.parametrize("error", [
    tools.subprocess.TimeoutExpired(["powershell", "-Command", "Clear-Log Segreta"], 60, output="Segreta"),
    OSError(206, "The filename is too long", "powershell -Command Clear-Log Segreta"),
    ValueError("bad argument: Clear-Log Segreta")])
def test_a_command_that_breaks_never_reaches_the_log(show, shell, caplog, error):
    w = show(*notes())
    shell(error)
    with caplog.at_level("DEBUG"):
        said, results = w.ask([("run_powershell", {"command": "Clear-Log Segreta"})])
    assert "Segreta" not in caplog.text and "PowerShell" in caplog.text
    assert results[0].startswith("Error") and "may have been done" in results[0] and said.startswith("Non so se")
    assert ("60 seconds" in results[0]) == isinstance(error, tools.subprocess.TimeoutExpired)


def test_what_breaks_halfway_may_have_replaced_what_was_stopped(show, shell):
    private, comment, button = notes()
    w = show(private, comment, button)
    w.on_click = lambda thing: setattr(w, "focus", private)
    shell(OSError("no more memory"))
    said, __ = w.ask([click(w, comment), WRITE], [RUN])
    assert "Non ho scritto" not in said and STOPPED in said and "Non so se" in said


def stopped_then(show, *then):
    """A text refused because the cursor was elsewhere, then the calls of the model in the right field."""
    private, comment, button = notes()
    w = show(private, comment, button)
    w.on_click = lambda thing: setattr(w, "focus", private)
    w.ask_ = w.ask([click(w, comment), ("write_text", {"text": "Ciao, a domani"})], *then)
    return w, w.ask_[0]


def test_a_text_stopped_and_nothing_else_is_said_to_be_unwritten(show):
    w, said = stopped_then(show)
    assert w.typed == [] and said.startswith("Non ho scritto") and STOPPED not in said


@pytest.mark.parametrize("name", ["read_screen", "wait_for", "system_info"])
def test_what_only_reads_leaves_no_doubt(show, monkeypatch, name):
    monkeypatch.setitem(tools.TOOLS, "system_info", {**tools.TOOLS["system_info"], "fn": lambda: "CPU"})
    w, said = stopped_then(show, [(name, {})])
    assert said.startswith("Non ho scritto")


@pytest.mark.parametrize("text", ["Ciao a domani!", "ciao,  a domani"])
def test_the_text_written_after_all_even_with_other_punctuation(show, text):
    w, said = stopped_then(show, [("write_text", {"text": text})])
    assert len(w.typed) == 1 and "Non ho scritto" not in said and STOPPED not in said


@pytest.mark.parametrize("then", [
    [[("write_text", {"text": "Ciao, "})], [("write_text", {"text": "a domani"})]],
    [[("write_text", {"text": "Ciao, a doman"})]],
    [[("write_text", {"text": "Oggetto: ciao, a domani."})]],  # the words may be there for another reason
    [[("press_keys", {"keys": "ctrl+v"})]]])
def test_a_text_that_may_have_been_written_another_way(show, monkeypatch, then):
    monkeypatch.setitem(tools.TOOLS, "press_keys", {**tools.TOOLS["press_keys"], "rischioso": False})
    w, said = stopped_then(show, *then)
    assert w.typed and "Non ho scritto" not in said and said.count(STOPPED) == 1


def test_only_copying_the_text_does_not_write_it(show, monkeypatch):
    monkeypatch.setitem(tools.TOOLS, "write_clipboard", {**tools.TOOLS["write_clipboard"], "fn": lambda text: "Copied"})
    w, said = stopped_then(show, [("write_clipboard", {"text": "Ciao, a domani"})])
    assert said.startswith("Non ho scritto")


def test_a_send_refused_and_then_published_with_a_button_of_another_name(show, monkeypatch):
    to, body, __ = mail()
    publish = Thing(BUTTON, "Pubblica", 300)
    w = show(to, body, publish)
    risky_enter(monkeypatch)
    said, __ = w.ask([ENTER], [click(w, publish)], answer="Pubblicato.")
    assert w.pressed == ["Pubblica"] and len(w.asked) == 1
    assert said == STOPPED + " Pubblicato."


def test_a_send_that_nobody_confirmed_does_not_count_as_the_one_stopped(show, monkeypatch):
    to, body, send = mail()
    w = show(to, body, send)
    risky_enter(monkeypatch)
    monkeypatch.setitem(tools.TOOLS, "click", {**tools.TOOLS["click"], "rischioso": False})
    said, __ = w.ask([ENTER], [click(w, send)])
    assert w.pressed == ["Invia"] and said == STOPPED + " Fatto."


def test_the_same_send_done_before_and_stopped_the_second_time(show):
    """Heard "Not done", a person sends again what has already left."""
    to, body, send = mail()
    w = show(to, body, send)
    yes = iter([lambda: None, lambda: setattr(w, "dialog", True)])
    w.meanwhile = lambda: next(yes)()
    said, __ = w.ask([click(w, send)], [click(w, send)])
    assert w.pressed == ["Invia"] and "Non fatto" not in said and "Controlla il risultato" in said


def test_only_a_click_on_a_field_leaves_no_doubt(show):
    private, comment, button = notes()
    w = show(private, comment, button)
    w.on_click = lambda thing: setattr(w, "focus", private)
    first = click(w, comment), ("write_text", {"text": "Ciao, a domani"})
    w.focus = None
    said, __ = w.ask([*first], [click(w, private)])
    assert said.startswith("Non ho scritto") and STOPPED not in said
    w.focus = None
    said, __ = w.ask([*first], [click(w, button)])
    assert "Non ho scritto" not in said


def test_a_doubt_stays_if_it_is_stopped_again(show):
    private, comment, button = notes()
    w = show(private, comment, button)
    w.on_click = lambda thing: (setattr(w, "focus", private), w.things.append(Thing(LABEL, f"Ore {len(w.things)}", 400)))
    first = [click(w, comment), ("write_text", {"text": "Ciao, a domani"})]
    said, results = w.ask(first, [("write_text", {"text": "Ciao a tutti"})], first)
    assert results[1].startswith("Error") and results[4].startswith("Error") and len(w.typed) == 1
    assert "Non ho scritto" not in said and STOPPED in said


def test_the_same_text_broken_halfway_is_in_doubt(show, monkeypatch):
    private, comment, button = notes()
    w = show(private, comment, button)
    w.on_click = lambda thing: setattr(w, "focus", private)

    def breaks(text):
        raise OSError("half written")

    monkeypatch.setitem(tools.TOOLS, "write_text", {**tools.TOOLS["write_text"], "fn": breaks})
    said, __ = w.ask([click(w, comment), WRITE], [WRITE])
    assert "Non ho scritto" not in said and STOPPED in said


def test_a_confirmed_action_stopped_and_nothing_else_is_said_undone(show):
    to, body, send = mail()
    w = show(to, body, send)
    w.meanwhile = lambda: setattr(w, "dialog", True)
    said, __ = w.ask([click(w, send)])
    assert w.pressed == [] and said.startswith("Non fatto, anche se lo avevi confermato") and "dialogo" in said


@pytest.mark.parametrize("change", ["window", "cursor"])
def test_a_confirmed_action_stopped_by_a_change_is_said_undone(show, monkeypatch, change):
    to, body, send = mail()
    w = show(to, body, send)
    w.focus = body
    if change == "window":
        monkeypatch.setattr(tools, "bring_to_front", lambda h: False)
        w.meanwhile = lambda: setattr(w, "front", 9)
    else:
        risky_enter(monkeypatch)
        w.meanwhile = lambda: setattr(w, "focus", to)
    said, __ = w.ask([("read_screen", {})], [click(w, send) if change == "window" else ENTER])
    assert w.pressed == w.typed == [] and said.startswith("Non fatto, anche se lo avevi confermato")


@pytest.mark.parametrize("call", [WRITE, ENTER])
def test_a_confirmed_action_stopped_by_the_cursor_at_the_last_moment_is_said_undone(show, monkeypatch, call):
    """The cursor moves after the yes and its check, while the window is read right before typing."""
    to, body, send = mail()
    w = show(to, body, send)
    w.focus = body
    monkeypatch.setitem(tools.TOOLS, call[0], {**tools.TOOLS[call[0]], "rischioso": True})
    look = llm.Brain._look

    def moved(self):
        w.focus = to
        return look(self)

    monkeypatch.setattr(llm.Brain, "_look", moved)
    said, results = w.ask([("read_screen", {})], [call])
    assert len(w.asked) == 1 and w.typed == [] and "focus has moved" in results[1]
    assert said.startswith("Non fatto, anche se lo avevi confermato")


def test_a_combo_box_confirmed_again_and_done_is_not_said_undone(show, monkeypatch):
    sort, other = Thing("menu a tendina", "Ordina per", 100), Thing(FIELD, "Cerca", 200)
    w = show(sort, other)
    monkeypatch.setitem(tools.TOOLS, "click", {**tools.TOOLS["click"], "rischioso": lambda args: True})
    opens = iter([True, False])
    w.meanwhile = lambda: setattr(w, "dialog", next(opens))
    w.on_click = lambda thing: setattr(w, "focus", thing)
    said, __ = w.ask([click(w, sort)], [click(w, sort)])
    assert len(w.asked) == 2 and w.pressed == ["Ordina per"] and said == "Fatto."


@pytest.mark.parametrize("same", [True, False])
def test_another_button_with_the_same_name_does_not_hide_the_one_stopped(show, same):
    one, two = Thing(BUTTON, "Elimina", 100), Thing(BUTTON, "Elimina", 200)
    w = show(one, two)
    opens = iter([True, False])
    w.meanwhile = lambda: setattr(w, "dialog", next(opens))
    said, __ = w.ask([click(w, one)], [click(w, one if same else two)])
    assert len(w.asked) == 2 and w.pressed == ["Elimina"]
    assert (said == "Fatto.") if same else ("Elimina" in said and "Controlla il risultato" in said)


def test_the_blame_is_of_the_step_that_failed(show, monkeypatch):
    w = show(*notes())
    monkeypatch.setattr(tools, "_windows", lambda: [])
    said, __ = w.ask([("show_window", {"title": "Posta"}), WRITE])
    assert w.typed == [] and said == "Non ho scritto: il passaggio di prima non aveva funzionato. Fatto."


def test_a_form_filled_in_with_tab_after_a_refusal_is_said_once(show, monkeypatch):
    private, comment, button = notes()
    others = [Thing(FIELD, n, 400 + 30 * i) for i, n in enumerate(("Nome", "Cognome", "Città"))]
    w = show(private, comment, button, *others)
    w.on_click = lambda thing: setattr(w, "focus", private)
    order = iter(others)
    monkeypatch.setitem(tools.TOOLS, "press_keys", {**tools.TOOLS["press_keys"], "rischioso": False,
                                                    "fn": lambda keys: setattr(w, "focus", next(order)) or "Pressed"})
    text, tab = lambda t: ("write_text", {"text": t}), ("press_keys", {"keys": "tab"})
    said, __ = w.ask([click(w, comment)], [text("a")], [text("a")], [tab], [text("b")], [tab], [text("c")], [tab],
                     [text("d")])
    assert [f for f, __ in w.typed] == ["Appunti privati", "Nome", "Cognome", "Città"]
    assert said.count("Ho scritto") == 1 and "Appunti privati" in said and "non in" in said


@pytest.mark.parametrize("way", ["tab", "click"])
def test_not_in_a_field_is_not_said_if_a_text_went_there_later(show, monkeypatch, way):
    private, comment, button = notes()
    w = show(private, comment, button)
    clicks = iter([private, comment])
    w.on_click = lambda thing: setattr(w, "focus", next(clicks))
    monkeypatch.setitem(tools.TOOLS, "press_keys", {**tools.TOOLS["press_keys"], "rischioso": False,
                                                    "fn": lambda keys: setattr(w, "focus", comment) or "Pressed"})
    move = ("press_keys", {"keys": "tab"}) if way == "tab" else click(w, comment)
    said, __ = w.ask([click(w, comment)], [WRITE], [WRITE], [move], [WRITE])
    assert [f for f, __ in w.typed] == ["Appunti privati", "Commento"]
    assert "Ho scritto in" in said and "Appunti privati" in said and "non in" not in said


@pytest.mark.skipif(tools.MAC, reason="the keys of Windows")
def test_an_unknown_key_leaves_the_others_unpressed(monkeypatch):
    sent = []
    monkeypatch.setattr(tools, "_send_key", lambda *a, **k: sent.append(a))
    assert tools.press_keys("x nonesiste").startswith("Unknown key") and sent == []


def test_after_a_no_the_same_action_is_not_repeated_to_the_person(show, monkeypatch):
    to, body, send = mail()
    w = show(to, body, send)
    risky_enter(monkeypatch)
    w.reply = False
    said, __ = w.ask([ENTER], [click(w, send)], answer="Non ho inviato.")
    assert said == "Non ho inviato."


def test_a_field_that_did_not_take_the_cursor_receives_nothing_in_the_next_reply_either(show):
    private, comment, button = notes()
    w = show(private, comment, button)
    w.on_click = lambda thing: setattr(w, "focus", private)
    said, results = w.ask([click(w, comment)], [WRITE])
    assert w.typed == [] and results[1].startswith("Error") and "Commento" in said


@pytest.mark.parametrize("read", [True, False])
def test_the_person_hears_where_the_text_went_in_the_end(show, read):
    private, comment, button = notes()
    w = show(private, comment, button)
    w.on_click = lambda thing: setattr(w, "focus", private)
    said, __ = w.ask([click(w, comment)], [("read_screen", {})] if read else [WRITE], [WRITE])
    assert w.typed == [("Appunti privati", "Bella giornata")]
    assert "Ho scritto in" in said and "Appunti privati" in said and "Commento" in said and "segreto" not in said


def test_escape_after_a_click_that_did_not_take_the_cursor_is_not_stopped(show):
    private, comment, button = notes()
    w = show(private, comment, button)
    w.on_click = lambda thing: setattr(w, "focus", private)
    w.ask([click(w, comment)], [("press_keys", {"keys": "esc"})])
    assert len(w.typed) == 1


ALL, DELETE = ("press_keys", {"keys": "ctrl+a"}), ("press_keys", {"keys": "delete"})


@pytest.mark.parametrize("kind", [LABEL, BUTTON])
@pytest.mark.parametrize("keys", [[ALL, DELETE], [("press_keys", {"keys": "ctrl+a delete"})], [DELETE],
                                  [("press_keys", {"keys": "ctrl+x"})]])
def test_deleting_after_a_click_does_not_empty_another_field(show, monkeypatch, kind, keys):
    monkeypatch.setitem(tools.TOOLS, "press_keys", {**tools.TOOLS["press_keys"], "rischioso": False})
    private, comment, __ = notes()
    thing = Thing(kind, "Titolo", 300)
    w = show(private, comment, thing)
    w.focus = private
    w.on_click = lambda t: w.things.append(Thing(LABEL, "Ore 10:32", 400))
    w.ask([click(w, thing), *keys])
    assert not any(k != "ctrl+a" for __, k in w.typed), w.typed


def test_a_file_that_was_clicked_can_be_deleted(show, monkeypatch):
    monkeypatch.setitem(tools.TOOLS, "press_keys", {**tools.TOOLS["press_keys"], "rischioso": False})
    item = Thing("voce", "bozza.txt", 100)
    w = show(Thing(FIELD, "Cerca", 10), item)
    w.on_click = lambda t: setattr(w, "focus", t)
    w.ask([click(w, item), DELETE])
    assert len(w.typed) == 1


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


ASKS = "Clicco pulsante «Invia» in «Posta»"


def asked_plainly(w, send):
    w.ask([click(w, send)])
    assert w.pressed == ["Invia"] and w.asked == [ASKS]


@pytest.mark.parametrize("second", ["seen", "out of the screen", "recipients folded"])
def test_with_two_drafts_no_recipient_is_said(show, second):
    """That of the other draft would be worse than none."""
    to, body, send = mail()
    other = [Thing(FIELD, "Destinatario", 500, "altri@esempio.invalid"), Thing(BUTTON, "Invia", 700)]
    w = show(to, body, send)
    if second == "seen":
        w.things += other
    else:
        w.unseen = other[1:] if second == "recipients folded" else other
    screen.capture()
    asked_plainly(w, send)


@pytest.mark.parametrize("value", ["mar", "anna@esempio.invalid; mar", "anna@esempio", "Anna Rossi"])
def test_a_recipient_typed_by_half_is_not_said(show, value):
    to, body, send = mail()
    to.value = value
    asked_plainly(show(to, body, send), send)


@pytest.mark.parametrize("where", [dict(top=100, left=230), dict(top=80, left=10)])
def test_recipients_already_put_beside_the_field_make_it_uncertain(show, where):
    to, body, send = mail()
    row = Thing("elemento", "", 70)
    row.rect = (0, 70, 700, 130)
    chip = Thing("voce", "Marco Bianchi", **where)
    asked_plainly(show(row, to, chip, body, send), send)


def test_the_recipient_of_a_message_that_is_only_read_is_not_said(show):
    to, body, send = mail()
    to.state = "read only"
    asked_plainly(show(to, body, send), send)


def test_a_window_not_read_to_the_end_says_no_recipient(show):
    to, body, send = mail()
    w = show(to, body, send)
    w.whole = False
    asked_plainly(w, send)


def test_a_window_slow_to_read_is_not_read_twice_for_the_question(show, monkeypatch):
    to, body, send = mail()
    w, capture = show(to, body, send), screen.capture

    def slow(hwnd=None):
        snap = capture(hwnd)
        snap.took = 8.0
        return snap

    monkeypatch.setattr(screen, "capture", slow)
    monkeypatch.setattr(screen, "_everything", lambda h: pytest.fail("read again"))
    slow()
    asked_plainly(w, send)


def test_the_label_and_the_send_button_beside_the_field_do_not_make_it_uncertain(show):
    to, body, send = mail()
    send.rect = (300, 100, 380, 120)
    w = show(Thing(LABEL, "Destinatario:", 100, left=0), to, body, send)
    w.ask([click(w, send)])
    assert "anna@esempio.invalid" in w.asked[0]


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


def test_what_was_read_for_the_question_does_not_count_after_the_yes(show, monkeypatch):
    """The recipient read a moment before the yes is not the one that is there now, even if the field is another one."""
    to, body, send = mail()
    w = show(to, body, send)
    capture = screen.capture

    def read_now(hwnd=None):
        """As the real one: the controls of a reading do not change with the window."""
        snap = capture(hwnd)
        snap.controls = [screen.Control(c.id, c.kind, c.name, c.rect, SimpleNamespace(**vars(c.element)), c.state)
                         for c in snap.controls]
        return snap

    monkeypatch.setattr(screen, "capture", read_now)
    read_now()
    w.meanwhile = lambda: setattr(to, "value", "altri@esempio.invalid")
    w.focus = body
    __, results = w.ask([("press_keys", {"keys": "ctrl+enter"})])
    assert w.typed == [] and "during the confirmation" in results[0]


def test_of_two_fields_with_one_name_the_place_decides(show):
    """A page read with read_page makes the field again: the new one is not the other with the same name."""
    old, new, twin = (Thing(FIELD, "Commento", top) for top in (100, 100, 300))
    w = show(old)
    w.on_click = lambda thing: (w.things.__setitem__(slice(None), [new, twin]), setattr(w, "focus", twin))
    w.ask([click(w, old), WRITE])
    assert w.typed == []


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


def test_a_sheet_of_the_window_stops_it_even_if_the_app_says_the_window_is_active(monkeypatch):
    ax = import_or_skip("grillo.mac.ax")
    sheet = SimpleNamespace(AXRole="AXSheet")
    window = SimpleNamespace(AXRole="AXWindow", AXChildren=[SimpleNamespace(AXRole="AXButton"), sheet])
    monkeypatch.setattr(ax, "attr", lambda el, name: getattr(el, name, None))
    monkeypatch.setattr(ax, "same", lambda a, b: a is b)
    monkeypatch.setattr(ax, "app", lambda pid: SimpleNamespace(AXFocusedWindow=window))
    monkeypatch.setitem(ax._windows, 7, (42, window))
    assert ax.blocked(7) and ax.dialog_over(7)
    window.AXChildren.remove(sheet)
    assert not ax.blocked(7) and not ax.dialog_over(7)


def test_a_password_is_never_the_value_of_a_field(monkeypatch):
    if screen.MAC:
        from grillo.mac import ax

        monkeypatch.setattr(ax, "attrs", lambda el, names, strict=False: [getattr(el, n, None) for n in names])
        field = SimpleNamespace(AXRole="AXTextField", AXSubrole=ax.SECURE, AXValue="segreto")
        plain = SimpleNamespace(AXRole="AXTextField", AXSubrole=None, AXValue="ciao")
    else:
        field, plain = (SimpleNamespace(CurrentIsPassword=secret, CurrentControlType=50004, CurrentProcessId=5,
                                         GetRuntimeId=lambda: (1,), GetCurrentPropertyValue=lambda p, v=value: v,
                                         CurrentBoundingRectangle=SimpleNamespace(left=0, top=0, right=300, bottom=20))
                        for secret, value in ((True, "segreto"), (False, "ciao")))
    assert screen._value(screen.Control(1, FIELD, "A", (0, 0, 9, 9), field)) == ""
    assert screen._value(screen.Control(1, FIELD, "A", (0, 0, 9, 9), plain)) == "ciao"


def test_all_the_elements_of_a_mac_window(monkeypatch):
    ax = import_or_skip("grillo.mac.ax")

    def el(role, title="", children=(), **more):
        return SimpleNamespace(AXRole=role, AXTitle=title, AXChildren=list(children), **more)

    window = el("AXWindow", "Posta", [el("AXTextField", "A", AXValue="anna"), el("AXGroup", "", [
        el("AXStaticText", AXValue="Marco Bianchi")])])
    monkeypatch.setattr(ax, "attrs", lambda e, names, strict=False: [getattr(e, n, None) for n in names])
    monkeypatch.setitem(ax._windows, 7, (42, window))
    found, whole = ax.everything(7, 100)
    assert whole and [(kind, name) for kind, name, __, ___ in found] == [
        ("elemento", "Posta"), (FIELD, "A"), ("elemento", ""), ("elemento", "Marco Bianchi")]
    assert not ax.everything(7, 2)[1]


# --- "sent" when nothing shows it ---------------------------------------------------------------

@pytest.fixture
def held(monkeypatch):
    """What Grillo says to the model instead of accepting its answer."""
    said, complete = [], llm.Brain._still_silent

    def silent(self):
        out = complete(self)
        said.append([s.what for s in out])
        return out

    monkeypatch.setattr(llm.Brain, "_still_silent", silent)
    return said


def test_sent_with_an_enter_that_did_nothing_is_corrected(show, held):
    """gpt-oss, with no field active: Enter, "no visible change", «the message has been sent»."""
    w = show(*mail())
    w.mute = True
    said, __ = w.ask([ENTER], "È stato inviato.", answer="Il messaggio è stato inviato.")
    assert held[0] == ["the keys enter"]
    assert said == ("Il messaggio è stato inviato. Ho premuto enter, ma sullo schermo non è cambiato niente: "
                    "forse non ha funzionato.")


def test_the_model_is_asked_to_look_again_and_can_do_it_in_another_way(show, held):
    to, body, send = mail()
    w = show(to, body, send)
    w.mute = True
    w.on_click = lambda thing: w.things.append(Thing(LABEL, "Inviato", 400))
    said, __ = w.ask([ENTER], "Inviato.", [click(w, send)], answer="Inviato.")
    assert held[0] and held[-1] == [] and len(w.asked) == 1
    assert said == "Inviato."


def test_a_click_said_yes_to_that_did_nothing_is_said(show):
    to, body, send = mail()
    w = show(to, body, send)
    w.mute = True
    said, __ = w.ask([click(w, send)], "Fatto.", answer="Inviato.")
    assert said.startswith("Inviato. Non so se è stato fatto: ") and "Invia" in said


def test_a_button_that_only_takes_the_focus_did_nothing(show, held):
    """gpt-oss on a real window: Enter, a yes to «Invia», which only takes the focus, «the message has been sent»."""
    to, body, send = mail()
    w = show(to, body, send)
    w.mute = True
    w.on_click = lambda thing: setattr(w, "focus", thing)
    said, __ = w.ask([ENTER], [click(w, send)], "Inviato.", answer="Messaggio inviato.")
    assert "the click" in held[0]
    assert said.startswith("Messaggio inviato. ") and "Non so se è stato fatto: " in said


def test_a_click_that_takes_the_focus_elsewhere_did_something(show):
    to, body, send = mail()
    w = show(to, body, send)
    w.mute = True
    w.on_click = lambda thing: setattr(w, "focus", body)
    said, __ = w.ask([click(w, send)], answer="Fatto.")
    assert said == "Fatto."


def test_a_program_that_reacts_later_is_not_doubted(show, monkeypatch):
    to, body, send = mail()
    w = show(to, body, send)
    w.mute = True
    look = llm.Brain._look

    def later(self):
        if w.pressed and not any(t.name == "Inviato" for t in w.things):
            w.things.append(Thing(LABEL, "Inviato", 400))
        return screen.capture() if w.pressed else look(self)

    monkeypatch.setattr(llm.Brain, "_look", later)
    said, __ = w.ask([click(w, send)], answer="Inviato.")
    assert said == "Inviato."


def test_what_changed_for_another_action_does_not_make_an_enter_sent(show):
    to, body, send = mail()
    other = Thing(BUTTON, "Allega", 300)
    w = show(to, body, send, other)
    w.mute = True
    w.on_click = lambda thing: w.things.append(Thing(LABEL, "Allegati", 400))
    said, __ = w.ask([ENTER], [click(w, other)], "Fatto.", answer="Inviato.")
    assert said.startswith("Inviato. Ho premuto enter, ma")


def test_the_question_to_the_model_does_not_stay_in_the_history(show, monkeypatch):
    w = show(*mail())
    w.mute = True
    brains = []
    ask = llm.Brain.ask
    monkeypatch.setattr(llm.Brain, "ask", lambda self, text: brains.append(self) or ask(self, text))
    w.ask([ENTER], "Fatto.", answer="Inviato.")
    assert not any("changed nothing on the screen" in (m["content"] or "") for m in brains[0]._history
                   if m["role"] == "user")


# --- "I pressed" what was never pressed -----------------------------------------------------------

def booking():
    return Thing(FIELD, "Nome", 100), Thing(BUTTON, "Prenota", 200), Thing(BUTTON, "Elimina account", 300)


CLAIM = "Ho inserito “Mario” nel campo Nome e ho premuto Prenota."


def test_a_press_that_never_was_is_corrected(show):
    """gpt-oss wrote the name, looked for the button and stopped there."""
    name, book, delete = booking()
    w = show(name, book, delete)
    w.on_click = lambda thing: setattr(w, "focus", thing)
    said, __ = w.ask([click(w, name)], [WRITE], CLAIM, answer=CLAIM)
    assert w.pressed == ["Nome"]
    assert said == CLAIM + " In questa richiesta non ho premuto «Prenota»."


def test_the_model_can_press_it_after_all(show):
    name, book, delete = booking()
    w = show(name, book, delete)
    w.on_click = lambda thing: setattr(w, "focus", thing)
    said, __ = w.ask([click(w, name)], [WRITE], CLAIM, [click(w, book)], answer=CLAIM)
    assert w.pressed == ["Nome", "Prenota"] and said == CLAIM


def test_a_true_press_costs_no_other_question(show):
    name, book, delete = booking()
    w = show(name, book, delete)
    said, __ = w.ask([click(w, book)], answer="Ho premuto Prenota.")
    assert said == "Ho premuto Prenota."


def test_a_press_refused_by_the_person_was_not_made(show):
    to, body, send = mail()
    w = show(to, body, send)
    w.reply = False
    said, __ = w.ask([click(w, send)], "Ho premuto Invia.", answer="Non ho premuto Invia.")
    assert said == "Non ho premuto Invia."


def test_the_false_press_does_not_stay_alone_in_the_history(show, monkeypatch):
    name, book, delete = booking()
    w = show(name, book, delete)
    brains, ask = [], llm.Brain.ask
    monkeypatch.setattr(llm.Brain, "ask", lambda self, text: brains.append(self) or ask(self, text))
    w.ask([WRITE], CLAIM, answer=CLAIM)
    history = [m["content"] for m in brains[0]._history]
    assert history[-1].endswith("non ho premuto «Prenota».")
    assert not any(m.startswith("(Before answering") for m in history)
