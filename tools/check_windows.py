# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the interface windows (phase 5), without a screen (Qt offscreen) and without Grillo open.

    .venv\\Scripts\\python tools\\check_windows.py
    ... --outcome FILE     also writes the outcome per step to FILE (JSON)

Checks that every setting in the schema has its control, that every control that takes
focus has a name for the reader, and that Apply saves and notifies the other processes. The
settings are in a temporary folder. The test with the real reader and real keys
(bench_settings) is another matter and needs the owner away from the keyboard.
"""

from __future__ import annotations

import argparse

from cliflags import add_flag
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.append(str(Path(__file__).resolve().parent))

import outcome  # noqa: E402

if __name__ == "__main__":
    outcome.remove_old(sys.argv[1:])  # before anything that can break: an old outcome must not stay

TMP: Path | None = None


def prepare() -> None:
    """The temporary folder, the environment and the imports that read it: only when the test runs, never at import
    (the tests of the flags import this file, and must leave no folder and no variable behind)."""
    global TMP, I, overlay
    global QAbstractButton, QAbstractSpinBox, QComboBox, QLineEdit, QListWidget, QPlainTextEdit, QTableWidget
    global QTreeWidget, QWidget
    os.environ["GRILLO_LANGUAGE"] = "it"   # the sentences checked here are the Italian ones
    TMP = Path(tempfile.mkdtemp(prefix="grillo-finestre-"))
    os.environ["GRILLO_SETTINGS"] = str(TMP / "settings.json")
    os.environ["GRILLO_POLICIES"] = "none"
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    for name in ("LETTORE_VELOCITA", "TTS_BACKEND"):  # in development the .env would pin them: here they are tried from the interface
        os.environ[name] = ""
    for name in ("OPENAI_API_KEY", "LLM_API_KEY"):  # as on a colleague's PC: the package has no keys
        os.environ[name] = ""

    from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QComboBox, QLineEdit, QListWidget,
                                   QPlainTextEdit, QTableWidget, QTreeWidget, QWidget)

    from grillo import settings as I
    from grillo import overlay

outcomes: list[dict] = []


def step(name: str, ok, detail_text: str = "") -> None:
    outcomes.append({"nome": name, "ok": bool(ok), "detto": str(detail_text)})
    print(f"{'ok' if ok else 'NO'}  {name}" + (f"  [{detail_text}]" if detail_text else ""), flush=True)


class FakeUi:
    """In place of the interface class: records what the windows ask for."""

    pid: dict = {}
    col = None

    def __init__(self):
        from grillo.ui.windows import History

        self.sent, self.spoken_texts, self.changed_ones = [], [], []
        self.history = History()

    def send(self, a, msg):
        self.sent.append((a, msg))

    def say(self, text, raw=False, col_focus=False):
        self.spoken_texts.append(text)

    def settings_changed(self, keys):
        self.changed_ones += keys
        return []

    def open_(self, what):
        self.sent.append(("apri", what))


def without_name(w: QWidget) -> list[str]:
    """The controls that take focus and have no name to say."""
    types = (QAbstractButton, QAbstractSpinBox, QComboBox, QLineEdit, QListWidget, QPlainTextEdit, QTableWidget,
            QTreeWidget)
    out = []
    for c in w.findChildren(QWidget):
        if isinstance(c, types) and c.focusPolicy() != 0 and not (c.accessibleName() or getattr(c, "text", lambda: "")()):
            out.append(f"{type(c).__name__}")
    return out


def fake_service() -> str:
    """An OpenAI-compatible service that only knows how to give the list of models, with the «right» key."""
    import http.server
    import json
    import threading

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if not self.path.endswith("/models"):
                self.send_response(404)
                self.end_headers()
                return
            ok = self.headers.get("Authorization") == "Bearer giusta"
            body = {"object": "list", "data": [{"id": m, "object": "model", "created": 0, "owned_by": "prova"}
                                                for m in ("modello-b", "text-embedding-x", "modello-a")]} if ok else \
                {"error": {"message": "chiave sbagliata", "type": "invalid_request_error"}}
            data = json.dumps(body).encode()
            self.send_response(200 if ok else 401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{s.server_address[1]}/v1"


def wait_until(app, cond, seconds: float = 10) -> bool:
    import time

    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.05)
    return False


def check_models(app, ui, guide) -> None:
    """The model search: on its own when you finish typing the key, in the wizard and in the settings."""
    from grillo.ui.settings_window import SettingsWindow

    url = fake_service()
    g = guide.Guide(ui)
    g.service.setCurrentIndex(g.service.findData("compatible"))
    g.address.setText(url)
    g.service_key.setText("giusta")
    g.service_key.editingFinished.emit()  # as when leaving the field
    found_ones = wait_until(app, lambda: g.model.count() == 2)
    step("wizard: once the key is entered, the models arrive by themselves (without embedding)", found_ones and
          [g.model.itemText(i) for i in range(g.model.count())] == ["modello-a", "modello-b"]
          and "2 modelli" in g.models_result, g.models_result)
    g.model.setEditText("modello-b")
    step("wizard: the chosen model goes into the brain settings", g._engine().get("engines.brain.model") ==
          "modello-b" and g._engine().get("services.compatible.url") == url)
    spoken_texts = len(ui.spoken_texts)
    g.service_key.setText("sbagliata")
    g.find_models(by_itself=False)
    rejected = wait_until(app, lambda: any("non è valida" in d for d in ui.spoken_texts[spoken_texts:]))
    step("wizard: with a wrong key it says so", rejected, "; ".join(ui.spoken_texts[spoken_texts:])[:120])

    w = SettingsWindow(ui)
    w.controls["engines.brain.service"].setCurrentIndex(w.controls["engines.brain.service"].findData("compatible"))
    w.controls["services.compatible.url"].setText(url)
    w.controls["services.compatible.key"].setText("giusta")
    w.find_models(by_itself=False)
    brain = w.controls["engines.brain.model"]
    found_ones = wait_until(app, lambda: brain.count() == 2 and w.models_result)
    step("settings: Search models fills the brain list and asks to choose", found_ones and
          any("Scegli il modello del cervello" in f for f in w.models_result), "; ".join(w.models_result))
    brain.setCurrentIndex(1)
    step("settings: the model chosen from the list is the field value",
          w._value("engines.brain.model") == "modello-b")
    w.close()


def tries() -> None:
    app = overlay.app()
    from grillo.ui import windows, guide
    from grillo.ui.settings_window import SettingsWindow

    ui = FakeUi()
    w = SettingsWindow(ui)
    missing = [k for k, spec in I.SCHEMA.items() if I.offered(spec) and k not in w.controls]
    step("settings: every key offered on this PC has its control", not missing, ", ".join(missing) or
          f"{len(w.controls)} controls, {w.categories.count()} categories")
    step("settings: all controls have a name", not without_name(w), ", ".join(without_name(w)))
    voice = w.controls["reader.voice_onecore"]
    step("settings: the OneCore voice is chosen from a list, with the default first",
          isinstance(voice, QComboBox) and not voice.isEditable() and voice.count() >= 2 and voice.itemData(0) == ""
          and voice.currentIndex() == 0, f"{voice.count() - 1} voci" if isinstance(voice, QComboBox) else type(voice).__name__)
    if isinstance(voice, QComboBox) and voice.count() >= 2:
        voice.setCurrentIndex(1)
        step("settings: after choosing a voice, the value to save is its name",
              w._value("reader.voice_onecore") == voice.itemText(1) != "", str(w._value("reader.voice_onecore")))
        voice.setCurrentIndex(0)
    engine = w.controls["reader.engine"]
    if isinstance(engine, QComboBox):
        before = engine.currentIndex()
        seen_ones = {}
        for choice in ("piper", "onecore", "sapi5", "sapi5_other"):
            engine.setCurrentIndex(engine.findData(choice))
            seen_ones[choice] = [k for k in ("reader.voice_piper", "reader.voice_onecore", "reader.voice_sapi5",
                                         "reader.voice_sapi5_other") if w._lines[k][0].isRowVisible(w._lines[k][1])]
        engine.setCurrentIndex(before)
        step("settings: only the voice of the chosen engine is shown",
              all(v == [f"reader.voice_{m}"] for m, v in seen_ones.items()), str(seen_ones))
    piper = w.controls["reader.voice_piper"]
    names = [piper.itemText(i) for i in range(piper.count())] if isinstance(piper, QComboBox) else []
    step("settings: the reader's Piper voice is chosen from a list, with «as the assistant» first",
          isinstance(piper, QComboBox) and not piper.isEditable() and names[:1] != []
          and names[0].startswith("Come la voce Piper dell'assistente")
          and piper.itemData(0) == "" and isinstance(w.controls["assistant.voice_piper"], QComboBox), ", ".join(names))
    after = w.categories.nextInFocusChain()
    while after is not w.categories and not (after.focusPolicy() & 0x1 and after.isEnabled()):
        after = after.nextInFocusChain()
    step("settings: Tab from the list goes to the first control of the page",
          w.pages.isAncestorOf(after) and after is w.controls[w._page_keys[0][0]],
          f"{type(after).__name__} «{after.accessibleName()}»")
    w.show()
    wrong = []
    for i, keys in enumerate(w._page_keys):
        w.categories.setCurrentRow(i)
        w.categories.setFocus()
        app.processEvents()
        w.focusNextChild()
        app.processEvents()
        f = app.focusWidget()
        first = next((w._lines[k][1] for k in keys if w._lines[k][0].isRowVisible(w._lines[k][1])), None)
        if keys and first is not None and not (f is first or first.isAncestorOf(f)):
            wrong.append(f"{w.categories.item(i).text()} -> {f.accessibleName() or type(f).__name__}")
    step("settings: from every category Tab goes to the first control (even if it is locked)", not wrong,
          "; ".join(wrong))
    w._show_advanced(False)
    web = [k for k in I.SCHEMA if I.SCHEMA[k].category == "web"]
    step("settings: a page with only advanced settings is not left empty",
          all(w._lines[k][0].isRowVisible(w._lines[k][1]) for k in web), ", ".join(web))
    w.controls["reader.rate"].setValue(7)
    w.controls["keyboard.echo_words"].setChecked(False)
    w.controls["services.openai.key"].setText("")  # empty: it does not touch the credentials
    w.applica()
    step("settings: Apply saves and notifies", I.SETTINGS.value("reader.rate") == 7
          and I.SETTINGS.value("keyboard.echo_words") is False
          and set(ui.changed_ones) == {"reader.rate", "keyboard.echo_words"}, ", ".join(ui.changed_ones))
    w._show_advanced(False)
    hidden_rows = sum(1 for k, (form, c) in w._lines.items() if not form.isRowVisible(c))
    w._show_advanced(True)
    from grillo.ui.settings_window import DEPENDS_ON

    # With the advanced ones everything is seen, except the fields of an engine that is not the chosen one.
    wrong = [k for k, (form, c) in w._lines.items()
                 if form.isRowVisible(c) != (k not in DEPENDS_ON or w._chosen(DEPENDS_ON[k][0]) in DEPENDS_ON[k][1])]
    step("settings: advanced settings hide and show", hidden_rows > 0 and not wrong,
          f"{hidden_rows} hidden" + (f"; wrong: {', '.join(wrong)}" if wrong else ""))
    w.close()

    for name, cls in (("menu", windows.MenuGrillo), ("comandi", windows.CommandsWindow),
                      ("dizionario", windows.DictionaryWindow), ("cronologia", windows.HistoryWindow),
                      ("diagnostica", windows.DiagnosticsWindow), ("guida", guide.Guide)):
        try:
            f = cls(ui)
            f.show()
            app.processEvents()
            step(f"{name}: opens and every control has a name", not without_name(f), ", ".join(without_name(f)))
            f.close()
        except Exception as e:
            step(f"{name}: opens and every control has a name", False, f"{type(e).__name__}: {e}")

    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    from grillo import commands

    c = windows.CommandsWindow(ui)
    branches = [c.tree.topLevelItem(i).text(0) for i in range(c.tree.topLevelItemCount())]
    step("commands: split by topic, plus the keys without Grillo",
          branches == [n for n, _ in commands.CATEGORIES] + [r[0] for r in commands.WITHOUT_GRILLO], ", ".join(branches))
    voice = c.voices["read_title"]
    c.tree.setCurrentItem(voice)
    step("commands: the voice says the key and the explanation", "Grillo più T" in voice.data(0, Qt.AccessibleTextRole)
          and commands.EXPLANATIONS["read_title"] in voice.data(0, Qt.AccessibleTextRole)
          and c.explanation.text() == commands.EXPLANATIONS["read_title"])
    done = c.applica("read_title", (True, False, 0x4B))  # Control+K: libero
    step("commands: a new key is saved and the reader knows it", done and "tasti" in ui.changed_ones
          and commands.custom().get("read_title") == (True, False, 0x4B)
          and "Control più K" in voice.text(1) and c.tree.currentItem() is voice)
    c.tree.setCurrentItem(c.tree.topLevelItem(0))
    step("commands: a topic cannot be changed", c._method() is None)
    cat = windows.KeyCapture(ui, "il titolo della finestra")
    cat.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key_Shift, Qt.ShiftModifier, 0, 0x10, 0, ""))
    shift_only = cat.key is None
    cat.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key_J, Qt.ShiftModifier, 0, 0x4A, 0, "J"))
    step("commands: the capture waits for the real key, with the modifiers", shift_only and cat.key == (False, True, 0x4A),
          str(cat.key))
    c._save({}, "")

    m = windows.MenuGrillo(ui)
    m.listing.setCurrentRow(0)
    m._choice(m.listing.currentItem())
    step("menu: Enter opens the chosen item", ("apri", "impostazioni") in ui.sent)

    d = windows.DictionaryWindow(ui)
    d._line({"written": "ACME", "spoken": "a ci emme e", "match_case": True})
    d._save()
    from grillo import dictionary

    step("dictionary: saves and notifies", dictionary.read_voices()[0]["spoken"] == "a ci emme e" and "dizionario" in ui.changed_ones)

    g = guide.Guide(ui)
    g.speed.setValue(-2)
    g.key.setCurrentIndex(1)
    g.accept()
    step("wizard: Finish saves the choices", I.SETTINGS.value("reader.rate") == -2
          and I.SETTINGS.value("keyboard.grillo_key") == "insert" and I.SETTINGS.value("general.first_start_done"))

    # Without a key (the package has none): the wizard says so before going on.
    if I.SETTINGS.value("services.openai.key"):
        step("wizard: test without key", False, "there is an OpenAI key in this user's credentials")
    else:
        g = guide.Guide(ui)
        g.assistant.setChecked(True)
        g.service.setCurrentIndex(g.service.findData("openai"))
        questions = []
        answer = {"r": guide.QMessageBox.No}
        guide.QMessageBox.question = lambda *a, **k: questions.append(a[2]) or answer["r"]  # no modal windows
        stop = not g.key_not_needed()
        answer["r"] = guide.QMessageBox.Yes
        forward = g.key_not_needed()
        step("wizard: without a key it asks before going on", stop and forward and len(questions) == 2
              and "chiave di OpenAI" in questions[0], questions[0][:70] if questions else "no question")
        g.service_key.setText("una-chiave-scritta")
        with_key = g.key_not_needed()
        g.service_key.clear()
        g.assistant.setChecked(False)
        without_assistant = g.key_not_needed()
        step("wizard: with the key typed or without the assistant it does not ask", with_key and without_assistant
              and len(questions) == 2)
        from grillo import provider

        outcome = provider.try_link()
        step("connection test without a key: clear sentence", outcome.startswith("Manca la chiave di OpenAI")
              and "API_KEY" not in outcome, outcome)
        try:
            provider.profile("cervello")
            step("without a key the profile raises MissingKey", False, "no error")
        except provider.MissingKey as e:
            step("without a key the profile raises MissingKey", e.service == "OpenAI", str(e))

    check_models(app, ui, guide)


def tidy() -> None:
    """Takes away the temporary folder of prepare(): every run of the tests made one, and none was ever removed."""
    if TMP is not None:
        shutil.rmtree(TMP, ignore_errors=True)  # a file still held by a process that did not close stays: never an error


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    add_flag(parser, "--outcome", "--esito", metavar="FILE", help="write the outcome per step to FILE", dest='outcome')
    args = parser.parse_args()
    try:
        prepare()
        tries()
        print(f"\n{sum(e['ok'] for e in outcomes)} of {len(outcomes)}", flush=True)
    except BaseException as e:
        code = outcome.write(args.outcome, "finestre", outcome.unique_names(outcomes), outcome.reason(e))
        tidy()
        if isinstance(e, SystemExit) and e.code in (None, 0):  # ended halfway: it did not succeed
            os._exit(code)
        raise
    code = outcome.write(args.outcome, "finestre", outcome.unique_names(outcomes))
    tidy()
    os._exit(code)


if __name__ == "__main__":
    if sys.platform != "win32":
        sys.exit("Windows only")
    main()
