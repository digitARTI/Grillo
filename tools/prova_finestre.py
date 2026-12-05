# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove delle finestre dell'interfaccia (fase 5), senza schermo (Qt offscreen) e senza Grillo aperto.

    .venv\\Scripts\\python tools\\prova_finestre.py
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

import esito  # noqa: E402

if __name__ == "__main__":
    esito.togli_vecchio(sys.argv[1:])  # prima di ciò che può rompersi: un esito vecchio non deve restare

TMP = Path(tempfile.mkdtemp(prefix="grillo-finestre-"))
os.environ["GRILLO_IMPOSTAZIONI"] = str(TMP / "impostazioni.json")
os.environ["GRILLO_CRITERI"] = "nessuno"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
for nome in ("LETTORE_VELOCITA", "TTS_BACKEND"):  # in sviluppo il .env le fisserebbe: qui si provano dall'interfaccia
    os.environ[nome] = ""
for nome in ("OPENAI_API_KEY", "LLM_API_KEY"):  # come sul PC di un collega: il pacchetto non ha chiavi
    os.environ[nome] = ""

from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QComboBox, QLineEdit,  # noqa: E402
                               QListWidget, QPlainTextEdit, QTableWidget, QTreeWidget, QWidget)

from grillo import impostazioni as I  # noqa: E402
from grillo import overlay  # noqa: E402

esiti: list[dict] = []


def passo(nome: str, ok, dettaglio: str = "") -> None:
    esiti.append({"nome": nome, "ok": bool(ok), "detto": str(dettaglio)})
    print(f"{'ok' if ok else 'NO'}  {nome}" + (f"  [{dettaglio}]" if dettaglio else ""), flush=True)


class FintaUi:
    """Al posto di interfaccia.Interfaccia: registra quello che le finestre chiedono."""

    pid: dict = {}
    col = None

    def __init__(self):
        from grillo.interfaccia.finestre import Cronologia

        self.inviati, self.detti, self.cambiate = [], [], []
        self.cronologia = Cronologia()

    def invia(self, a, msg):
        self.inviati.append((a, msg))

    def dici(self, testo, grezzo=False, col_focus=False):
        self.detti.append(testo)

    def impostazioni_cambiate(self, chiavi):
        self.cambiate += chiavi
        return []

    def apri(self, cosa):
        self.inviati.append(("apri", cosa))


def senza_nome(w: QWidget) -> list[str]:
    """I controlli che prendono il focus e non hanno un nome da dire."""
    tipi = (QAbstractButton, QAbstractSpinBox, QComboBox, QLineEdit, QListWidget, QPlainTextEdit, QTableWidget,
            QTreeWidget)
    out = []
    for c in w.findChildren(QWidget):
        if isinstance(c, tipi) and c.focusPolicy() != 0 and not (c.accessibleName() or getattr(c, "text", lambda: "")()):
            out.append(f"{type(c).__name__}")
    return out


def servizio_finto() -> str:
    """Un servizio compatibile con OpenAI che sa solo dare l'elenco dei modelli, con la chiave «giusta»."""
    import http.server
    import json
    import threading

    class Gestore(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if not self.path.endswith("/models"):
                self.send_response(404)
                self.end_headers()
                return
            ok = self.headers.get("Authorization") == "Bearer giusta"
            corpo = {"object": "list", "data": [{"id": m, "object": "model", "created": 0, "owned_by": "prova"}
                                                for m in ("modello-b", "text-embedding-x", "modello-a")]} if ok else \
                {"error": {"message": "chiave sbagliata", "type": "invalid_request_error"}}
            dati = json.dumps(corpo).encode()
            self.send_response(200 if ok else 401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(dati)))
            self.end_headers()
            self.wfile.write(dati)

        def log_message(self, *a):
            pass

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Gestore)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{s.server_address[1]}/v1"


def aspetta_che(app, cond, secondi: float = 10) -> bool:
    import time

    fine = time.monotonic() + secondi
    while time.monotonic() < fine:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.05)
    return False


def prova_modelli(app, ui, guida) -> None:
    """La ricerca dei modelli: da sola quando si finisce di scrivere la chiave, nella procedura e nelle impostazioni."""
    from grillo.interfaccia.finestra_impostazioni import FinestraImpostazioni

    url = servizio_finto()
    g = guida.Guida(ui)
    g.servizio.setCurrentIndex(g.servizio.findData("compatibile"))
    g.indirizzo.setText(url)
    g.chiave.setText("giusta")
    g.chiave.editingFinished.emit()  # come quando si esce dal campo
    trovati = aspetta_che(app, lambda: g.modello.count() == 2)
    passo("guida: finita la chiave, i modelli arrivano da soli (senza embedding)", trovati and
          [g.modello.itemText(i) for i in range(g.modello.count())] == ["modello-a", "modello-b"]
          and "2 modelli" in g.esito_modelli, g.esito_modelli)
    g.modello.setEditText("modello-b")
    passo("guida: il modello scelto va nelle impostazioni del cervello", g._motore().get("motori.cervello.modello") ==
          "modello-b" and g._motore().get("servizi.compatibile.indirizzo") == url)
    detti = len(ui.detti)
    g.chiave.setText("sbagliata")
    g.cerca_modelli(da_solo=False)
    rifiutata = aspetta_che(app, lambda: any("non è valida" in d for d in ui.detti[detti:]))
    passo("guida: con una chiave sbagliata lo dice", rifiutata, "; ".join(ui.detti[detti:])[:120])

    w = FinestraImpostazioni(ui)
    w.controlli["motori.cervello.servizio"].setCurrentIndex(w.controlli["motori.cervello.servizio"].findData("compatibile"))
    w.controlli["servizi.compatibile.indirizzo"].setText(url)
    w.controlli["servizi.compatibile.chiave"].setText("giusta")
    w.cerca_modelli(da_solo=False)
    cervello = w.controlli["motori.cervello.modello"]
    trovati = aspetta_che(app, lambda: cervello.count() == 2 and w.esito_modelli)
    passo("impostazioni: Cerca i modelli riempie l'elenco del cervello e chiede di sceglierlo", trovati and
          any("Scegli il modello del cervello" in f for f in w.esito_modelli), "; ".join(w.esito_modelli))
    cervello.setCurrentIndex(1)
    passo("impostazioni: il modello scelto dall'elenco è il valore del campo",
          w._valore("motori.cervello.modello") == "modello-b")
    w.close()


def prove() -> None:
    app = overlay.app()
    from grillo.interfaccia import finestre, guida
    from grillo.interfaccia.finestra_impostazioni import FinestraImpostazioni

    ui = FintaUi()
    w = FinestraImpostazioni(ui)
    mancano = [k for k in I.SCHEMA if k not in w.controlli]
    passo("impostazioni: ogni chiave dello schema ha il suo controllo", not mancano, ", ".join(mancano) or
          f"{len(w.controlli)} controlli, {w.categorie.count()} categorie")
    passo("impostazioni: tutti i controlli hanno un nome", not senza_nome(w), ", ".join(senza_nome(w)))
    voce = w.controlli["lettore.voce_onecore"]
    passo("impostazioni: la voce OneCore si sceglie da un elenco, con la predefinita per prima",
          isinstance(voce, QComboBox) and not voce.isEditable() and voce.count() >= 2 and voce.itemData(0) == ""
          and voce.currentIndex() == 0, f"{voce.count() - 1} voci" if isinstance(voce, QComboBox) else type(voce).__name__)
    if isinstance(voce, QComboBox) and voce.count() >= 2:
        voce.setCurrentIndex(1)
        passo("impostazioni: scelta una voce, il valore da salvare è il suo nome",
              w._valore("lettore.voce_onecore") == voce.itemText(1) != "", str(w._valore("lettore.voce_onecore")))
        voce.setCurrentIndex(0)
    motore = w.controlli["lettore.motore"]
    if isinstance(motore, QComboBox):
        prima = motore.currentIndex()
        visti = {}
        for scelta in ("piper", "onecore", "sapi5", "sapi5_altre"):
            motore.setCurrentIndex(motore.findData(scelta))
            visti[scelta] = [k for k in ("lettore.voce_piper", "lettore.voce_onecore", "lettore.voce_sapi5",
                                         "lettore.voce_sapi5_altre") if w._righe[k][0].isRowVisible(w._righe[k][1])]
        motore.setCurrentIndex(prima)
        passo("impostazioni: si vede solo la voce del motore scelto",
              all(v == [f"lettore.voce_{m}"] for m, v in visti.items()), str(visti))
    piper = w.controlli["lettore.voce_piper"]
    nomi = [piper.itemText(i) for i in range(piper.count())] if isinstance(piper, QComboBox) else []
    passo("impostazioni: la voce Piper del lettore si sceglie da un elenco, con «come l'assistente» per prima",
          isinstance(piper, QComboBox) and not piper.isEditable() and nomi[:1] != []
          and nomi[0].startswith("Come la voce Piper dell'assistente")
          and piper.itemData(0) == "" and isinstance(w.controlli["assistente.voce_piper"], QComboBox), ", ".join(nomi))
    dopo = w.categorie.nextInFocusChain()
    while dopo is not w.categorie and not (dopo.focusPolicy() & 0x1 and dopo.isEnabled()):
        dopo = dopo.nextInFocusChain()
    passo("impostazioni: da Tab dall'elenco si va al primo controllo della pagina",
          w.pagine.isAncestorOf(dopo) and dopo is w.controlli["generale.avvisa_altri_lettori"],
          f"{type(dopo).__name__} «{dopo.accessibleName()}»")
    w.show()
    sbagliate = []
    for i, chiavi in enumerate(w._pagine_chiavi):
        w.categorie.setCurrentRow(i)
        w.categorie.setFocus()
        app.processEvents()
        w.focusNextChild()
        app.processEvents()
        f = app.focusWidget()
        primo = next((w._righe[k][1] for k in chiavi if w._righe[k][0].isRowVisible(w._righe[k][1])), None)
        if chiavi and primo is not None and not (f is primo or primo.isAncestorOf(f)):
            sbagliate.append(f"{w.categorie.item(i).text()} -> {f.accessibleName() or type(f).__name__}")
    passo("impostazioni: da ogni categoria Tab va al primo controllo (anche se è fissato)", not sbagliate,
          "; ".join(sbagliate))
    w._mostra_avanzate(False)
    web = [k for k in I.SCHEMA if I.SCHEMA[k].categoria == "web"]
    passo("impostazioni: una pagina con sole avanzate non resta vuota",
          all(w._righe[k][0].isRowVisible(w._righe[k][1]) for k in web), ", ".join(web))
    w.controlli["lettore.velocita"].setValue(7)
    w.controlli["tastiera.eco_parole"].setChecked(False)
    w.controlli["servizi.openai.chiave"].setText("")  # vuota: non tocca le credenziali
    w.applica()
    passo("impostazioni: Applica salva e avvisa", I.IMPOSTAZIONI.valore("lettore.velocita") == 7
          and I.IMPOSTAZIONI.valore("tastiera.eco_parole") is False
          and set(ui.cambiate) == {"lettore.velocita", "tastiera.eco_parole"}, ", ".join(ui.cambiate))
    w._mostra_avanzate(False)
    nascoste = sum(1 for k, (forma, c) in w._righe.items() if not forma.isRowVisible(c))
    w._mostra_avanzate(True)
    from grillo.interfaccia.finestra_impostazioni import DIPENDE

    # Con le avanzate si vede tutto, tranne i campi di un motore che non è quello scelto.
    sbagliate = [k for k, (forma, c) in w._righe.items()
                 if forma.isRowVisible(c) != (k not in DIPENDE or w._scelto(DIPENDE[k][0]) in DIPENDE[k][1])]
    passo("impostazioni: le avanzate si nascondono e si mostrano", nascoste > 0 and not sbagliate,
          f"{nascoste} nascoste" + (f"; sbagliate: {', '.join(sbagliate)}" if sbagliate else ""))
    w.close()

    for nome, cls in (("menu", finestre.MenuGrillo), ("comandi", finestre.FinestraComandi),
                      ("dizionario", finestre.FinestraDizionario), ("cronologia", finestre.FinestraCronologia),
                      ("diagnostica", finestre.FinestraDiagnostica), ("guida", guida.Guida)):
        try:
            f = cls(ui)
            f.show()
            app.processEvents()
            passo(f"{nome}: si apre e ogni controllo ha un nome", not senza_nome(f), ", ".join(senza_nome(f)))
            f.close()
        except Exception as e:
            passo(f"{nome}: si apre e ogni controllo ha un nome", False, f"{type(e).__name__}: {e}")

    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    from grillo import comandi

    c = finestre.FinestraComandi(ui)
    rami = [c.albero.topLevelItem(i).text(0) for i in range(c.albero.topLevelItemCount())]
    passo("comandi: divisi per argomento, più i tasti senza Grillo",
          rami == [n for n, _ in comandi.CATEGORIE] + [r[0] for r in comandi.SENZA_GRILLO], ", ".join(rami))
    voce = c.voci["leggi_titolo"]
    c.albero.setCurrentItem(voce)
    passo("comandi: la voce dice tasto e spiegazione", "Grillo più T" in voce.data(0, Qt.AccessibleTextRole)
          and comandi.SPIEGAZIONI["leggi_titolo"] in voce.data(0, Qt.AccessibleTextRole)
          and c.spiegazione.text() == comandi.SPIEGAZIONI["leggi_titolo"])
    fatto = c.applica("leggi_titolo", (True, False, 0x4B))  # Control+K: libero
    passo("comandi: un tasto nuovo si salva e il lettore lo sa", fatto and "tasti" in ui.cambiate
          and comandi.personalizzati().get("leggi_titolo") == (True, False, 0x4B)
          and "Control più K" in voce.text(1) and c.albero.currentItem() is voce)
    c.albero.setCurrentItem(c.albero.topLevelItem(0))
    passo("comandi: un argomento non si cambia", c._metodo() is None)
    cat = finestre.CatturaTasto(ui, "il titolo della finestra")
    cat.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key_Shift, Qt.ShiftModifier, 0, 0x10, 0, ""))
    shift_solo = cat.tasto is None
    cat.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key_J, Qt.ShiftModifier, 0, 0x4A, 0, "J"))
    passo("comandi: la cattura aspetta il tasto vero, con i modificatori", shift_solo and cat.tasto == (False, True, 0x4A),
          str(cat.tasto))
    c._salva({}, "")

    m = finestre.MenuGrillo(ui)
    m.elenco.setCurrentRow(0)
    m._scelta(m.elenco.currentItem())
    passo("menu: Invio apre la voce scelta", ("apri", "impostazioni") in ui.inviati)

    d = finestre.FinestraDizionario(ui)
    d._riga({"scritto": "ACME", "detto": "a ci emme e", "maiuscole": True})
    d._salva()
    from grillo import dizionario

    passo("dizionario: si salva e avvisa", dizionario.leggi_voci()[0]["detto"] == "a ci emme e" and "dizionario" in ui.cambiate)

    g = guida.Guida(ui)
    g.velocita.setValue(-2)
    g.tasto.setCurrentIndex(1)
    g.accept()
    passo("guida: Fine salva le scelte", I.IMPOSTAZIONI.valore("lettore.velocita") == -2
          and I.IMPOSTAZIONI.valore("tastiera.tasto_grillo") == "ins" and I.IMPOSTAZIONI.valore("generale.guida_fatta"))

    # Senza chiave (il pacchetto non ne ha): la procedura lo dice prima di andare avanti.
    if I.IMPOSTAZIONI.valore("servizi.openai.chiave"):
        passo("guida: prova senza chiave", False, "c'è una chiave di OpenAI nelle credenziali di questo utente")
    else:
        g = guida.Guida(ui)
        g.assistente.setChecked(True)
        g.servizio.setCurrentIndex(g.servizio.findData("openai"))
        domande = []
        risposta = {"r": guida.QMessageBox.No}
        guida.QMessageBox.question = lambda *a, **k: domande.append(a[2]) or risposta["r"]  # niente finestre modali
        ferma = not g.senza_chiave_va_bene()
        risposta["r"] = guida.QMessageBox.Yes
        avanti = g.senza_chiave_va_bene()
        passo("guida: senza chiave chiede prima di andare avanti", ferma and avanti and len(domande) == 2
              and "chiave di OpenAI" in domande[0], domande[0][:70] if domande else "nessuna domanda")
        g.chiave.setText("una-chiave-scritta")
        con_chiave = g.senza_chiave_va_bene()
        g.chiave.clear()
        g.assistente.setChecked(False)
        senza_assistente = g.senza_chiave_va_bene()
        passo("guida: con la chiave scritta o senza assistente non chiede", con_chiave and senza_assistente
              and len(domande) == 2)
        from grillo import provider

        esito = provider.prova_collegamento()
        passo("prova del collegamento senza chiave: frase chiara", esito.startswith("Manca la chiave di OpenAI")
              and "API_KEY" not in esito, esito)
        try:
            provider.profilo("cervello")
            passo("senza chiave il profilo dà MancaChiave", False, "nessun errore")
        except provider.MancaChiave as e:
            passo("senza chiave il profilo dà MancaChiave", e.servizio == "OpenAI", str(e))

    prova_modelli(app, ui, guida)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    parser.add_argument("--esito", metavar="FILE", help="scrive in FILE l'esito per passo")
    args = parser.parse_args()
    try:
        prove()
        print(f"\n{sum(e['ok'] for e in esiti)} su {len(esiti)}", flush=True)
    except BaseException as e:
        codice = esito.scrivi(args.esito, "finestre", esito.nomi_unici(esiti), esito.motivo(e))
        if isinstance(e, SystemExit) and e.code in (None, 0):  # finita a metà: non è riuscita
            os._exit(codice)
        raise
    os._exit(esito.scrivi(args.esito, "finestre", esito.nomi_unici(esiti)))


if __name__ == "__main__":
    main()
