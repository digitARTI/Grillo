# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove delle finestre dell'interfaccia (fase 5), senza schermo (Qt offscreen) e senza Grillo aperto.

    .venv\\Scripts\\python tools\\check_windows.py
    ... --esito FILE     in più scrive l'esito per passo in FILE (JSON)

Controlla che ogni impostazione dello schema abbia il suo controllo, che ogni controllo che prende
il focus abbia un nome per il lettore, e che Applica salvi e avvisi gli altri processi. Le
impostazioni sono in una cartella temporanea. La prova con il lettore vero e i tasti veri
(bench_impostazioni) è un'altra cosa e vuole il proprietario lontano dalla tastiera.
"""

import argparse
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.append(str(Path(__file__).resolve().parent))

import outcome  # noqa: E402

if __name__ == "__main__":
    outcome.remove_old(sys.argv[1:])  # prima di ciò che può rompersi: un esito vecchio non deve restare

TMP = Path(tempfile.mkdtemp(prefix="grillo-finestre-"))
os.environ["GRILLO_IMPOSTAZIONI"] = str(TMP / "impostazioni.json")
os.environ["GRILLO_CRITERI"] = "nessuno"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
for name in ("LETTORE_VELOCITA", "TTS_BACKEND"):  # in sviluppo il .env le fisserebbe: qui si provano dall'interfaccia
    os.environ[name] = ""
for name in ("OPENAI_API_KEY", "LLM_API_KEY"):  # come sul PC di un collega: il pacchetto non ha chiavi
    os.environ[name] = ""

from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QComboBox, QLineEdit,  # noqa: E402
                               QListWidget, QPlainTextEdit, QTableWidget, QTreeWidget, QWidget)

from grillo import settings as I  # noqa: E402
from grillo import overlay  # noqa: E402

outcomes: list[dict] = []


def step(name: str, ok, detail_text: str = "") -> None:
    outcomes.append({"nome": name, "ok": bool(ok), "detto": str(detail_text)})
    print(f"{'ok' if ok else 'NO'}  {name}" + (f"  [{detail_text}]" if detail_text else ""), flush=True)


class FakeUi:
    """Al posto di interfaccia.Interfaccia: registra quello che le finestre chiedono."""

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
    """I controlli che prendono il focus e non hanno un nome da dire."""
    types = (QAbstractButton, QAbstractSpinBox, QComboBox, QLineEdit, QListWidget, QPlainTextEdit, QTableWidget,
            QTreeWidget)
    out = []
    for c in w.findChildren(QWidget):
        if isinstance(c, types) and c.focusPolicy() != 0 and not (c.accessibleName() or getattr(c, "text", lambda: "")()):
            out.append(f"{type(c).__name__}")
    return out


def fake_service() -> str:
    """Un servizio compatibile con OpenAI che sa solo dare l'elenco dei modelli, con la chiave «giusta»."""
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
    """La ricerca dei modelli: da sola quando si finisce di scrivere la chiave, nella procedura e nelle impostazioni."""
    from grillo.ui.settings_window import SettingsWindow

    url = fake_service()
    g = guide.Guide(ui)
    g.service.setCurrentIndex(g.service.findData("compatibile"))
    g.address.setText(url)
    g.key.setText("giusta")
    g.key.editingFinished.emit()  # come quando si esce dal campo
    found_ones = wait_until(app, lambda: g.model.count() == 2)
    step("guida: finita la chiave, i modelli arrivano da soli (senza embedding)", found_ones and
          [g.model.itemText(i) for i in range(g.model.count())] == ["modello-a", "modello-b"]
          and "2 modelli" in g.models_result, g.models_result)
    g.model.setEditText("modello-b")
    step("guida: il modello scelto va nelle impostazioni del cervello", g._engine().get("motori.cervello.modello") ==
          "modello-b" and g._engine().get("servizi.compatibile.indirizzo") == url)
    spoken_texts = len(ui.spoken_texts)
    g.key.setText("sbagliata")
    g.find_models(by_itself=False)
    rejected = wait_until(app, lambda: any("non è valida" in d for d in ui.spoken_texts[spoken_texts:]))
    step("guida: con una chiave sbagliata lo dice", rejected, "; ".join(ui.spoken_texts[spoken_texts:])[:120])

    w = SettingsWindow(ui)
    w.controls["motori.cervello.servizio"].setCurrentIndex(w.controls["motori.cervello.servizio"].findData("compatibile"))
    w.controls["servizi.compatibile.indirizzo"].setText(url)
    w.controls["servizi.compatibile.chiave"].setText("giusta")
    w.find_models(by_itself=False)
    brain = w.controls["motori.cervello.modello"]
    found_ones = wait_until(app, lambda: brain.count() == 2 and w.models_result)
    step("impostazioni: Cerca i modelli riempie l'elenco del cervello e chiede di sceglierlo", found_ones and
          any("Scegli il modello del cervello" in f for f in w.models_result), "; ".join(w.models_result))
    brain.setCurrentIndex(1)
    step("impostazioni: il modello scelto dall'elenco è il valore del campo",
          w._value("motori.cervello.modello") == "modello-b")
    w.close()


def tries() -> None:
    app = overlay.app()
    from grillo.ui import windows, guide
    from grillo.ui.settings_window import SettingsWindow

    ui = FakeUi()
    w = SettingsWindow(ui)
    missing = [k for k in I.SCHEMA if k not in w.controls]
    step("impostazioni: ogni chiave dello schema ha il suo controllo", not missing, ", ".join(missing) or
          f"{len(w.controls)} controlli, {w.categories.count()} categorie")
    step("impostazioni: tutti i controlli hanno un nome", not without_name(w), ", ".join(without_name(w)))
    voice = w.controls["lettore.voce_onecore"]
    step("impostazioni: la voce OneCore si sceglie da un elenco, con la predefinita per prima",
          isinstance(voice, QComboBox) and not voice.isEditable() and voice.count() >= 2 and voice.itemData(0) == ""
          and voice.currentIndex() == 0, f"{voice.count() - 1} voci" if isinstance(voice, QComboBox) else type(voice).__name__)
    if isinstance(voice, QComboBox) and voice.count() >= 2:
        voice.setCurrentIndex(1)
        step("impostazioni: scelta una voce, il valore da salvare è il suo nome",
              w._value("lettore.voce_onecore") == voice.itemText(1) != "", str(w._value("lettore.voce_onecore")))
        voice.setCurrentIndex(0)
    engine = w.controls["lettore.motore"]
    if isinstance(engine, QComboBox):
        before = engine.currentIndex()
        seen_ones = {}
        for choice in ("piper", "onecore", "sapi5", "sapi5_altre"):
            engine.setCurrentIndex(engine.findData(choice))
            seen_ones[choice] = [k for k in ("lettore.voce_piper", "lettore.voce_onecore", "lettore.voce_sapi5",
                                         "lettore.voce_sapi5_altre") if w._lines[k][0].isRowVisible(w._lines[k][1])]
        engine.setCurrentIndex(before)
        step("impostazioni: si vede solo la voce del motore scelto",
              all(v == [f"lettore.voce_{m}"] for m, v in seen_ones.items()), str(seen_ones))
    piper = w.controls["lettore.voce_piper"]
    names = [piper.itemText(i) for i in range(piper.count())] if isinstance(piper, QComboBox) else []
    step("impostazioni: la voce Piper del lettore si sceglie da un elenco, con «come l'assistente» per prima",
          isinstance(piper, QComboBox) and not piper.isEditable() and names[:1] != []
          and names[0].startswith("Come la voce Piper dell'assistente")
          and piper.itemData(0) == "" and isinstance(w.controls["assistente.voce_piper"], QComboBox), ", ".join(names))
    after = w.categories.nextInFocusChain()
    while after is not w.categories and not (after.focusPolicy() & 0x1 and after.isEnabled()):
        after = after.nextInFocusChain()
    step("impostazioni: da Tab dall'elenco si va al primo controllo della pagina",
          w.pages.isAncestorOf(after) and after is w.controls["generale.avvisa_altri_lettori"],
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
    step("impostazioni: da ogni categoria Tab va al primo controllo (anche se è fissato)", not wrong,
          "; ".join(wrong))
    w._show_advanced(False)
    web = [k for k in I.SCHEMA if I.SCHEMA[k].category == "web"]
    step("impostazioni: una pagina con sole avanzate non resta vuota",
          all(w._lines[k][0].isRowVisible(w._lines[k][1]) for k in web), ", ".join(web))
    w.controls["lettore.velocita"].setValue(7)
    w.controls["tastiera.eco_parole"].setChecked(False)
    w.controls["servizi.openai.chiave"].setText("")  # vuota: non tocca le credenziali
    w.applica()
    step("impostazioni: Applica salva e avvisa", I.SETTINGS.value("lettore.velocita") == 7
          and I.SETTINGS.value("tastiera.eco_parole") is False
          and set(ui.changed_ones) == {"lettore.velocita", "tastiera.eco_parole"}, ", ".join(ui.changed_ones))
    w._show_advanced(False)
    hidden_rows = sum(1 for k, (form, c) in w._lines.items() if not form.isRowVisible(c))
    w._show_advanced(True)
    from grillo.ui.settings_window import DEPENDS_ON

    # Con le avanzate si vede tutto, tranne i campi di un motore che non è quello scelto.
    wrong = [k for k, (form, c) in w._lines.items()
                 if form.isRowVisible(c) != (k not in DEPENDS_ON or w._chosen(DEPENDS_ON[k][0]) in DEPENDS_ON[k][1])]
    step("impostazioni: le avanzate si nascondono e si mostrano", hidden_rows > 0 and not wrong,
          f"{hidden_rows} nascoste" + (f"; sbagliate: {', '.join(wrong)}" if wrong else ""))
    w.close()

    for name, cls in (("menu", windows.MenuGrillo), ("comandi", windows.CommandsWindow),
                      ("dizionario", windows.DictionaryWindow), ("cronologia", windows.HistoryWindow),
                      ("diagnostica", windows.DiagnosticsWindow), ("guida", guide.Guide)):
        try:
            f = cls(ui)
            f.show()
            app.processEvents()
            step(f"{name}: si apre e ogni controllo ha un nome", not without_name(f), ", ".join(without_name(f)))
            f.close()
        except Exception as e:
            step(f"{name}: si apre e ogni controllo ha un nome", False, f"{type(e).__name__}: {e}")

    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    from grillo import commands

    c = windows.CommandsWindow(ui)
    branches = [c.tree.topLevelItem(i).text(0) for i in range(c.tree.topLevelItemCount())]
    step("comandi: divisi per argomento, più i tasti senza Grillo",
          branches == [n for n, _ in commands.CATEGORIES] + [r[0] for r in commands.WITHOUT_GRILLO], ", ".join(branches))
    voice = c.voices["leggi_titolo"]
    c.tree.setCurrentItem(voice)
    step("comandi: la voce dice tasto e spiegazione", "Grillo più T" in voice.data(0, Qt.AccessibleTextRole)
          and commands.EXPLANATIONS["leggi_titolo"] in voice.data(0, Qt.AccessibleTextRole)
          and c.explanation.text() == commands.EXPLANATIONS["leggi_titolo"])
    done = c.applica("leggi_titolo", (True, False, 0x4B))  # Control+K: libero
    step("comandi: un tasto nuovo si salva e il lettore lo sa", done and "tasti" in ui.changed_ones
          and commands.custom().get("leggi_titolo") == (True, False, 0x4B)
          and "Control più K" in voice.text(1) and c.tree.currentItem() is voice)
    c.tree.setCurrentItem(c.tree.topLevelItem(0))
    step("comandi: un argomento non si cambia", c._method() is None)
    cat = windows.KeyCapture(ui, "il titolo della finestra")
    cat.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key_Shift, Qt.ShiftModifier, 0, 0x10, 0, ""))
    shift_only = cat.key is None
    cat.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key_J, Qt.ShiftModifier, 0, 0x4A, 0, "J"))
    step("comandi: la cattura aspetta il tasto vero, con i modificatori", shift_only and cat.key == (False, True, 0x4A),
          str(cat.key))
    c._save({}, "")

    m = windows.MenuGrillo(ui)
    m.listing.setCurrentRow(0)
    m._choice(m.listing.currentItem())
    step("menu: Invio apre la voce scelta", ("apri", "impostazioni") in ui.sent)

    d = windows.DictionaryWindow(ui)
    d._line({"scritto": "ACME", "detto": "a ci emme e", "maiuscole": True})
    d._save()
    from grillo import dictionary

    step("dizionario: si salva e avvisa", dictionary.read_voices()[0]["detto"] == "a ci emme e" and "dizionario" in ui.changed_ones)

    g = guide.Guide(ui)
    g.speed.setValue(-2)
    g.key.setCurrentIndex(1)
    g.accept()
    step("guida: Fine salva le scelte", I.SETTINGS.value("lettore.velocita") == -2
          and I.SETTINGS.value("tastiera.tasto_grillo") == "ins" and I.SETTINGS.value("generale.guida_fatta"))

    # Senza chiave (il pacchetto non ne ha): la procedura lo dice prima di andare avanti.
    if I.SETTINGS.value("servizi.openai.chiave"):
        step("guida: prova senza chiave", False, "c'è una chiave di OpenAI nelle credenziali di questo utente")
    else:
        g = guide.Guide(ui)
        g.assistant.setChecked(True)
        g.service.setCurrentIndex(g.service.findData("openai"))
        questions = []
        answer = {"r": guide.QMessageBox.No}
        guide.QMessageBox.question = lambda *a, **k: questions.append(a[2]) or answer["r"]  # niente finestre modali
        stop = not g.key_not_needed()
        answer["r"] = guide.QMessageBox.Yes
        forward = g.key_not_needed()
        step("guida: senza chiave chiede prima di andare avanti", stop and forward and len(questions) == 2
              and "chiave di OpenAI" in questions[0], questions[0][:70] if questions else "nessuna domanda")
        g.key.setText("una-chiave-scritta")
        with_key = g.key_not_needed()
        g.key.clear()
        g.assistant.setChecked(False)
        without_assistant = g.key_not_needed()
        step("guida: con la chiave scritta o senza assistente non chiede", with_key and without_assistant
              and len(questions) == 2)
        from grillo import provider

        outcome = provider.try_link()
        step("prova del collegamento senza chiave: frase chiara", outcome.startswith("Manca la chiave di OpenAI")
              and "API_KEY" not in outcome, outcome)
        try:
            provider.profile("cervello")
            step("senza chiave il profilo dà MancaChiave", False, "nessun errore")
        except provider.MissingKey as e:
            step("senza chiave il profilo dà MancaChiave", e.service == "OpenAI", str(e))

    check_models(app, ui, guide)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    parser.add_argument("--esito", metavar="FILE", help="scrive in FILE l'esito per passo", dest='outcome')
    args = parser.parse_args()
    try:
        tries()
        print(f"\n{sum(e['ok'] for e in outcomes)} su {len(outcomes)}", flush=True)
    except BaseException as e:
        code = outcome.write(args.outcome, "finestre", outcome.unique_names(outcomes), outcome.reason(e))
        if isinstance(e, SystemExit) and e.code in (None, 0):  # finita a metà: non è riuscita
            os._exit(code)
        raise
    os._exit(outcome.write(args.outcome, "finestre", outcome.unique_names(outcomes)))


if __name__ == "__main__":
    main()
