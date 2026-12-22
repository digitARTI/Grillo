# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The assistant on macOS (grillo/mac and the Mac branches of tools, screen, llm and __main__), without touching
the real desktop: the accessibility, the keys and the apps are faked. Only on macOS (PyObjC)."""

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "darwin":
    pytest.skip("solo su macOS", allow_module_level=True)
pytest.importorskip("ApplicationServices")

from grillo import desktop, llm, screen, tools  # noqa: E402
from grillo.mac import ax, keyboard, system  # noqa: E402


# --- ax: kinds, names, reading of a window -----------------------------------------

def test_roles_become_the_kinds_of_screen():
    assert ax.kind("AXButton", None) == "pulsante"
    assert ax.kind("AXRadioButton", "AXTabButton") == "scheda"  # the subrole wins
    assert ax.kind("AXTextField", "AXSearchField") == "campo di testo"
    assert ax.kind("AXGroup", None) is None
    assert set(ax.ROLES.values()) | set(ax.SUBROLES.values()) <= set(screen._KINDS)


def test_the_name_is_the_title_then_the_description_then_the_hint_of_a_field():
    assert ax.name_of("AXButton", "Invia", "freccia", None, None) == "Invia"
    assert ax.name_of("AXButton", "", "Indietro", None, None) == "Indietro"
    assert ax.name_of("AXTextField", "", "", "Anna", "Cerca") == "Cerca"  # the value is not the name of a field
    assert ax.name_of("AXRow", None, None, "Riga 1", None) == "Riga 1"
    assert ax.name_of("AXSlider", None, None, 5, None) == ""


class Node:
    def __init__(self, role, rect=None, title="", value=None, enabled=True, subrole=None, children=()):
        self.role, self.rect, self.title, self.value = role, rect, title, value
        self.enabled, self.subrole, self.children = enabled, subrole, list(children)


@pytest.fixture
def fake_tree(monkeypatch):
    """A window 0,0-400,300 with a button, a field, a text, a disabled button, one out of the window and a group
    whose children are read."""
    window = Node("AXWindow", (0, 0, 400, 300), "Posta", children=[
        Node("AXButton", (10, 10, 60, 30), "Invia"),
        Node("AXTextField", (10, 40, 300, 60), "", value="ciao"),
        Node("AXStaticText", (10, 70, 200, 90), value="Nuovo messaggio"),
        Node("AXButton", (70, 10, 120, 30), "Elimina", enabled=False),
        Node("AXButton", (10, 900, 60, 920), "Sotto"),
        Node("AXGroup", (0, 100, 400, 300), children=[Node("AXCheckBox", (10, 110, 30, 130), "Ricevuta")]),
        Node("AXTextArea", (0, 140, 400, 300), "", value="Caro Mario,\nti scrivo"),
    ])

    def attrs(el, names, strict=False):
        values = {"AXRole": el.role, "AXSubrole": el.subrole, "AXTitle": el.title, "AXDescription": "",
                  "AXValue": el.value, "AXPlaceholderValue": None, "AXPosition": el.rect, "AXSize": el.rect,
                  "AXEnabled": el.enabled, "AXChildren": el.children}
        return [values[n] for n in names]

    monkeypatch.setattr(ax, "attrs", attrs)
    monkeypatch.setattr(ax, "frame", lambda p, s: p)
    monkeypatch.setattr(ax, "element", lambda w: window if w == 5 else None)
    monkeypatch.setattr(ax, "rect", lambda w: window.rect)
    return window


def test_a_window_is_read_in_order_without_the_hidden_and_the_disabled(fake_tree):
    controls, texts = ax.read(5, 600, 800)
    assert [(k, n) for k, n, r, el in controls] == [("pulsante", "Invia"), ("campo di testo", ""),
                                                    ("casella", "Ricevuta"), ("campo di testo", "")]
    assert texts == ["Nuovo messaggio", "Caro Mario,\nti scrivo"]  # the text of a document is read too


def test_the_password_fields_of_a_window_are_found(fake_tree):
    fake_tree.children.append(Node("AXGroup", (0, 200, 400, 240), children=[
        Node("AXTextField", (10, 210, 200, 230), "Password", value="••••", subrole="AXSecureTextField")]))
    assert ax.secure_fields(5) == [(10, 210, 200, 230)]
    assert ax.secure_fields(6) == []


def test_an_app_that_stops_answering_has_not_said_where_the_passwords_are(fake_tree, monkeypatch):
    def hung(el, names, strict=False):
        raise ax.Hung("AXSubrole")

    monkeypatch.setattr(ax, "attrs", hung)
    with pytest.raises(ax.Hung):
        ax.secure_fields(5)


@pytest.mark.parametrize("subrole, value", [("AXSecureTextField", ""), (None, "segreta")])
def test_what_is_in_a_password_field_is_not_read(monkeypatch, subrole, value):
    monkeypatch.setattr(ax, "attr", lambda el, name: "field")
    monkeypatch.setattr(ax, "attrs", lambda el, names: ["AXTextField", subrole, "Accesso", "", "segreta", None])
    assert ax.focused() == ("campo di testo", "Accesso", value)


def test_capture_numbers_the_controls_as_on_windows(fake_tree, monkeypatch):
    monkeypatch.setattr(desktop, "foreground", lambda: 5)
    monkeypatch.setattr(desktop, "title", lambda w: "Posta")
    monkeypatch.setattr(desktop, "rect", lambda w: (0, 0, 400, 300))
    monkeypatch.setattr(desktop, "pid", lambda w: 0)
    monkeypatch.setattr(screen, "focused_label", lambda: "")
    monkeypatch.setattr(screen, "_needs_ocr", lambda snap: False)
    monkeypatch.setattr(screen, "is_own", lambda w: False)
    snap = screen.capture()
    again = screen.capture()
    assert [c.label() for c in snap.controls] == ["button «Invia»", "text field «(no name)»", "check box «Ricevuta»",
                                                  "text field «(no name)»"]
    assert [c.id for c in snap.controls] == [c.id for c in again.controls]  # the same numbers at the next reading
    assert screen.last is again
    assert [c.state for c in snap.controls] == ["", "", "", ""]  # the box gives no value: not known
    fake_tree.children[5].children[0].value = 1
    assert [c.state for c in screen.capture().controls] == ["", "", "checked", ""]
    fake_tree.children[5].children[0].value = 0
    assert [c.state for c in screen.capture().controls] == ["", "", "not checked", ""]


def test_a_click_uses_the_accessibility_command_and_otherwise_the_mouse(monkeypatch):
    pressed, clicks = [], []
    monkeypatch.setattr(ax, "press", lambda el, kind: pressed.append(kind) or el == "si")
    monkeypatch.setattr(keyboard, "click", lambda x, y: clicks.append((x, y)))
    assert screen._click(screen.Control(1, "pulsante", "Invia", (0, 0, 10, 20), "si")) == "ax"
    assert screen._click(screen.Control(2, "pulsante", "Altro", (0, 0, 10, 20), "no")) == "mouse"
    assert screen._click(screen.Control(3, "scritta", "Testo", (10, 10, 30, 30), None)) == "mouse"
    assert pressed == ["pulsante", "pulsante"] and clicks == [(5, 10), (20, 20)]


def test_a_sheet_takes_the_title_of_its_window(monkeypatch):
    window = SimpleNamespace(AXTitle="Senza nome", AXRole="AXWindow")
    sheet = SimpleNamespace(AXTitle="", AXRole="AXSheet", AXParent=window)
    monkeypatch.setattr(ax, "element", lambda w: {1: window, 2: sheet}[w])
    monkeypatch.setattr(ax, "attr", lambda el, name: getattr(el, name, None))
    assert ax.title(2) == "Senza nome" and ax.title(1) == "Senza nome"


def test_the_apps_are_asked_to_the_system_each_time():
    """NSWorkspace's list stays as it was at start without a run loop: TextEdit opened later was missing."""
    import subprocess
    import time

    if system.running("calcolatrice"):
        pytest.skip("la Calcolatrice è già aperta: la prova non chiude le app dell'utente")
    p = subprocess.Popen(["/usr/bin/open", "-g", "-j", "-a", "Calculator"])
    p.wait()
    try:
        for __ in range(40):
            if system.running("calcolatrice"):
                break
            time.sleep(0.25)
        assert system.running("calcolatrice")
    finally:
        for a in system.running("calcolatrice"):
            a.terminate()


# --- tools: keys, text, programs --------------------------------------------------------

@pytest.fixture
def keys_sent(monkeypatch):
    sent = []
    monkeypatch.setattr(keyboard, "combo", lambda keys: sent.append(list(keys)))
    monkeypatch.setattr(keyboard, "write", lambda text: sent.append(text))
    monkeypatch.setattr(tools, "_active_title", lambda: "TextEdit")
    monkeypatch.setattr(desktop, "foreground", lambda: 7)
    monkeypatch.setattr(tools.time, "sleep", lambda s: None)
    monkeypatch.setattr(tools, "_place", lambda w: ("textedit", ""))
    tools.forget_typed()
    return sent


def test_the_mac_keys_and_their_synonyms(keys_sent):
    assert tools.press_keys("command+f option+giù win+space ⌘+a") == "Pressed command+f option+giù win+space ⌘+a in «TextEdit»"
    assert keys_sent == [["cmd", "f"], ["alt", "giu"], ["cmd", "spazio"], ["cmd", "a"]]


def test_a_wrong_key_sends_nothing(keys_sent):
    assert tools.press_keys("cmd+a pippo+x").startswith("Unknown key")
    assert keys_sent == []


def test_write_text_goes_as_text_and_is_remembered_for_the_confirmation(keys_sent, monkeypatch):
    monkeypatch.setattr(screen, "focused_label", lambda: "")
    tools.write_text("ci vediamo domani alle dieci")
    assert keys_sent == ["ci vediamo domani alle dieci"]
    assert tools._sends({"keys": "enter"})  # Enter after a message asks first, as on Windows


@pytest.mark.parametrize("keys", ["cmd+w", "cmd+q", "cmd+backspace", "cmd+shift+backspace", "cmd+enter"])
def test_the_mac_shortcuts_that_close_send_or_delete_ask_first(keys, monkeypatch):
    monkeypatch.setattr(desktop, "foreground", lambda: 7)
    assert tools._sends({"keys": keys})


def test_powershell_is_off_on_the_mac_and_the_web_pages_are_on():
    names = {s["function"]["name"] for s in tools.schemas()}
    assert "run_powershell" not in names
    assert {"read_page", "ask_page", "browse_goal"} <= names
    assert {"press_keys", "read_screen", "click", "open_program"} <= names
    assert "cmd" in tools.TOOLS["press_keys"]["schema"]["function"]["description"]


def test_an_app_is_found_by_its_name_in_italian_or_in_english(monkeypatch, tmp_path):
    apps = [("Calcolatrice", tmp_path / "Calculator.app"), ("Calculator", tmp_path / "Calculator.app"),
            ("TextEdit", tmp_path / "TextEdit.app"), ("Google Chrome", tmp_path / "Google Chrome.app")]
    monkeypatch.setattr(system, "_apps", lambda: apps)
    assert system.find_app("calcolatrice").name == "Calculator.app"
    assert system.find_app("Blocco note").name == "TextEdit.app"
    assert system.find_app("chrome").name == "Google Chrome.app"
    assert system.find_app("Photoshop") is None


def test_open_program_opens_the_app_and_waits_for_its_window(monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr(system, "find_app", lambda name: tmp_path / "TextEdit.app")
    monkeypatch.setattr(system, "open_path", lambda p, app=None: opened.append(p))
    monkeypatch.setattr(tools, "_windows", lambda: [])
    monkeypatch.setattr(tools, "_to_front_when_open", lambda before: "Senza titolo")
    assert tools.open_program("TextEdit") == "TextEdit opened, in the foreground «Senza titolo»"
    assert opened == [tmp_path / "TextEdit.app"]


def test_close_program_quits_the_app_politely(monkeypatch):
    app = SimpleNamespace(localizedName=lambda: "TextEdit", isTerminated=lambda: True)
    quit_ = []
    monkeypatch.setattr(system, "running", lambda name: [app])
    monkeypatch.setattr(system, "quit_app", lambda a: quit_.append(a))
    monkeypatch.setattr(tools.time, "sleep", lambda s: None)
    assert tools.close_program("textedit") == "Closed TextEdit"
    assert quit_ == [app]
    assert tools.describe_call("close_program", {"name": "textedit"}) == tools._("Close {name}").format(name="TextEdit")


# --- the model, the console, the single Grillo ------------------------------------------

def test_the_prompt_speaks_of_a_mac_and_of_its_shortcuts():
    prompt = llm.system_prompt()
    assert "{user}'s Mac" in prompt and "Windows PC" not in prompt and "cmd+c" in prompt
    prompt.format(user="Anna", language="Italian", now="lunedì", where="", plan="", journal="")


def test_grillo_s_terminal_window_is_its_own_and_the_others_are_not(monkeypatch):
    monkeypatch.setattr(ax, "ancestors", lambda: {100, 200})
    monkeypatch.setattr(desktop, "pid", lambda w: {1: 100, 2: 100, 3: 300}[w])
    monkeypatch.setattr(desktop, "title", lambda w: {1: "Grillo — python", 2: "zsh", 3: "Grillo"}[w])
    assert screen.is_own(1) and not screen.is_own(2) and not screen.is_own(3)


def test_a_second_grillo_does_not_start(monkeypatch, tmp_path):
    from grillo import instance

    monkeypatch.setenv("APPDATA", str(tmp_path))   # where the lock is
    first = instance.lock()
    assert first is not None and instance.lock() is None
    first.close()
    assert instance.lock() is not None


def test_the_glass_card_stays_on_screen_when_grillo_is_not_the_active_app(tmp_path, monkeypatch):
    """A Qt Tool window hides when its app is no longer the active one: after the Write field the card vanished
    as soon as the work app came back in front (and with it its buttons for VoiceOver)."""
    import os

    pytest.importorskip("PySide6", reason="without PySide6 there is no card")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from grillo import overlay

    monkeypatch.setattr(overlay, "data_dir", lambda: tmp_path)
    app = QApplication.instance() or QApplication([])
    card = overlay.Overlay(on_event=lambda ev: None)
    try:
        assert card.testAttribute(Qt.WA_MacAlwaysShowToolWindow)
    finally:
        card.deleteLater()
        app.processEvents()


# --- an app that does not answer -------------------------------------------------------

def test_the_time_limit_of_the_questions_comes_with_ax():
    """The assistant loads ax.py and never events.py: the limit must be set there."""
    import subprocess

    code = ("import ApplicationServices as AS\n"
            "limits = []\n"
            "AS.AXUIElementSetMessagingTimeout = lambda el, seconds: limits.append(seconds)\n"
            "import sys, grillo.mac.ax as ax\n"
            "assert 'grillo.mac.events' not in sys.modules\n"
            "assert limits == [ax.TIMEOUT], limits")
    done = subprocess.run([sys.executable, "-c", code], cwd=ax.__file__.rsplit("/grillo/", 1)[0], capture_output=True,
                          text=True)
    assert done.returncode == 0, done.stderr


def _silent_after(monkeypatch, fake_tree, n, seconds):
    """The app answers n questions about its elements, then each one fails after that many seconds."""
    asked, clock, real = [], [0.0], ax.attrs

    def attrs(el, names, **options):
        asked.append(el.title or el.value)
        if len(asked) <= n:
            return real(el, names)
        clock[0] += seconds
        if options.get("strict"):
            raise ax.Hung("AXRole")
        return [None] * len(names)

    monkeypatch.setattr(ax, "attrs", attrs)
    monkeypatch.setattr(ax, "answer", lambda el, name: "AXWindow")
    monkeypatch.setattr(ax, "time", SimpleNamespace(monotonic=lambda: clock[0]), raising=False)
    return asked


def test_a_window_that_stops_answering_is_read_as_far_as_it_goes(fake_tree, monkeypatch):
    asked = _silent_after(monkeypatch, fake_tree, 3, ax.TIMEOUT)
    controls, texts = ax._read(5, 600, 800)
    assert [c[1] for c in controls] == ["Invia", ""] and texts == []
    assert len(asked) == 4  # each of the others would wait as long


def test_one_element_that_fails_at_once_does_not_stop_the_reading(fake_tree, monkeypatch):
    asked = _silent_after(monkeypatch, fake_tree, 3, 0.0)  # a dead page inside a window that is alive
    ax._read(5, 600, 800)
    assert len(asked) == 8


def test_a_hung_window_is_asked_once(fake_tree, monkeypatch):
    def hung(el, name):
        raise ax.Hung(name)

    asked = _silent_after(monkeypatch, fake_tree, 0, ax.TIMEOUT)
    monkeypatch.setattr(ax, "answer", hung)
    assert ax._read(5, 600, 800) == ([], []) and asked == []


def test_a_press_the_app_has_not_answered_is_not_done_again(monkeypatch):
    """A button that opens a dialog can answer only when that closes: a click after it would press it twice."""
    done = []
    monkeypatch.setattr(ax, "attr_actions", lambda el: ["AXPress", "AXConfirm"])
    monkeypatch.setattr(ax.AS, "AXUIElementPerformAction", lambda el, action: done.append(action) or ax.CANNOT_COMPLETE)
    assert ax.press("el", "pulsante") is True and done == ["AXPress"]


# --- the assistant inside the whole Grillo ---------------------------------------------

def test_assistant_main_runs_the_run_loop_on_mac(monkeypatch):
    import sys as _sys
    import threading

    from grillo import assistant, route, stt

    loops, made, links = [], [], []

    class FakeRunLoop:
        def runUntilDate_(self, date):
            loops.append(threading.current_thread())
            if len(loops) >= 3 and links:  # the supervisor asks to quit, once the assistant has its channel
                links[0].callback({"t": "esci"}, b"")

    class FakeLink:
        def __init__(self, name, callback, on_closed=None):
            self.callback = callback
            links.append(self)

        def send(self, *a, **k):
            pass

        ask = reply = send

    class FakeGrillo:
        def __init__(self, **kw):
            made.append(threading.current_thread())
            self.brain = SimpleNamespace(cancel=lambda: None)
            self.speaker = SimpleNamespace(stop=lambda: None)

    foundation = SimpleNamespace(
        NSRunLoop=SimpleNamespace(currentRunLoop=lambda: FakeRunLoop()),
        NSDate=SimpleNamespace(dateWithTimeIntervalSinceNow_=lambda s: s))
    monkeypatch.setitem(_sys.modules, "Foundation", foundation)
    monkeypatch.setattr(assistant.platform, "MAC", True)
    monkeypatch.setattr(assistant, "Link", FakeLink)
    monkeypatch.setattr(stt, "whisper_missing", lambda: False)
    monkeypatch.setattr(route, "prepare", lambda: None)
    monkeypatch.setattr(assistant.settings, "read", lambda key: False if key != "decider.engine" else "cloud")
    monkeypatch.setattr(assistant, "Pronunciation", lambda: SimpleNamespace(load=lambda: None))

    assistant.main(FakeGrillo)

    main = threading.main_thread()
    assert len(loops) >= 3 and all(t is main for t in loops)
    assert [t.name for t in made] == ["assistente"]
