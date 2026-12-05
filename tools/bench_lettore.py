# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prova dal vivo del lettore di schermo: cosa dice e dopo quanto dal tasto.

    .venv\\Scripts\\python tools\\bench_lettore.py            muto: misura fino alla consegna dell'audio
    .venv\\Scripts\\python tools\\bench_lettore.py --suona    con la voce vera (aggiunge la latenza delle casse)
    ... --esito FILE                                        in più scrive l'esito per passo in FILE (JSON)

Apre una finestra di prova, la porta in primo piano e ci manda tasti veri (Tab, spazio, lettere,
comandi con il tasto Grillo). Per una decina di secondi tastiera e primo piano sono occupati:
non toccare niente finché non si chiude. A PC bloccato non funziona.
"""

import argparse
import ctypes
import faulthandler
import logging
import os
import statistics
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

import esito  # noqa: E402

if __name__ == "__main__":
    esito.togli_vecchio(sys.argv[1:])  # prima di ciò che può rompersi: un esito vecchio non deve restare

from grillo.lettore import Lettore  # noqa: E402
from grillo.parlato import FASI, Voce  # noqa: E402

user32 = ctypes.windll.user32
TAB, SPAZIO, INS, CTRL, GIU, DESTRA, MAIUSC, INVIO = 0x09, 0x20, 0x2D, 0x11, 0x28, 0x27, 0x10, 0x0D
TITOLO = "Prova del lettore"
PAUSA = 0.6  # tra un tasto e l'altro: abbastanza perché la frase parta


def percentile(valori: list[float], p: float) -> float:
    """Il valore sotto cui sta il p per cento dei casi (il più vicino, senza interpolare)."""
    ordinati = sorted(valori)
    return ordinati[max(0, round(len(ordinati) * p / 100) - 1)]


def stampa_fasi(per_fase: dict[str, list[float]]) -> None:
    """Dove va il tempo, fase per fase (vedi grillo.parlato.FASI). Una fase che manca in un passo
    (l'eco di un tasto non aspetta eventi di Windows) non conta in quella riga."""
    print(f"\n  {'fase':12s} {'passi':>5s} {'p50':>6s} {'p95':>6s} {'p99':>6s} {'max':>6s}   (ms)")
    for f, v in per_fase.items():
        if v:
            print(f"  {f:12s} {len(v):5d} {percentile(v, 50):6.1f} {percentile(v, 95):6.1f} "
                  f"{percentile(v, 99):6.1f} {max(v):6.1f}")


def tasto(vk: int, giu: bool = True, su: bool = True) -> None:
    if giu:
        user32.keybd_event(vk, 0, 0, 0)
    if su:
        user32.keybd_event(vk, 0, 2, 0)


def finestra():
    # Qt solo nel processo della finestra: caricarlo in quello del lettore inizializza COM sul thread
    # principale in un modo che blocca le iscrizioni agli eventi di UI Automation.
    from PySide6 import QtWidgets

    w = QtWidgets.QWidget()
    w.setWindowTitle(TITOLO)
    lay = QtWidgets.QVBoxLayout(w)
    nome = QtWidgets.QLineEdit()
    nome.setAccessibleName("Nome")
    ricorda = QtWidgets.QCheckBox("Ricordami")
    scelta = QtWidgets.QComboBox()
    scelta.setAccessibleName("Reparto")
    scelta.addItems(["Vendite", "Acquisti", "Magazzino"])
    elenco = QtWidgets.QListWidget()
    elenco.setAccessibleName("Documenti")
    elenco.addItems(["Preventivo", "Ordine", "Fattura"])
    invia = QtWidgets.QPushButton("Invia")
    spento = QtWidgets.QPushButton("Elimina")
    spento.setEnabled(False)  # Tab lo salta: dal pulsante Invia si torna al campo
    note = QtWidgets.QPlainTextEdit(chr(10).join(("Prima riga", "Seconda riga qui", "Terza")))
    note.setAccessibleName("Note")
    note.setTabChangesFocus(True)
    for x in (nome, ricorda, scelta, elenco, invia, spento, note):
        lay.addWidget(x)
    w.resize(360, 460)
    return w


def in_primo_piano(hwnd: int) -> bool:
    if user32.GetForegroundWindow() == hwnd:
        return True
    # Windows concede il primo piano a chi ha appena mandato un tasto. Prima un tasto che non fa
    # niente; Alt solo se non basta, perché accende la barra dei menu della finestra che lo riceve.
    for vk in (0xE8, 0x12):
        tasto(vk)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.4)
        if user32.GetForegroundWindow() == hwnd:
            return True
    return False


def copione(lettore: Lettore, hwnd: int, esito: dict) -> None:
    try:
        if not in_primo_piano(hwnd):
            esito["errore"] = "la finestra di prova non è andata in primo piano (PC bloccato?)"
            return
        voce, passi = lettore.voce, []
        esito["passi"] = passi  # anche se la prova si interrompe, i passi fatti restano

        def passo(nome: str, azione, atteso: str) -> None:
            voce.aspetta(4)
            if user32.GetForegroundWindow() != hwnd:
                # Qualcuno sta usando il PC: i tasti finirebbero nella sua finestra.
                raise RuntimeError("la finestra di prova ha perso il primo piano: prova interrotta")
            n_detto, n_misure, n_fasi = len(voce.detto), len(voce.misure), len(voce.fasi)
            azione()
            time.sleep(PAUSA)
            detto = list(voce.detto)[n_detto:]
            ms = [m for _, m in list(voce.misure)[n_misure:]]
            fasi = [f for _, f in list(voce.fasi)[n_fasi:]]
            passi.append({"passo": nome, "atteso": atteso, "detto": detto, "ms": ms[0] if ms else None,
                          "fasi": fasi[0] if fasi else None,
                          "ok": any(atteso.lower() in d.lower() for d in detto)})

        time.sleep(0.5)
        passo("Tab: casella", lambda: tasto(TAB), "Ricordami, casella di controllo, non selezionata")
        passo("Spazio: spunta", lambda: tasto(SPAZIO), "selezionata")
        passo("Tab: combinata", lambda: tasto(TAB), "Reparto, casella combinata")
        passo("Giù: valore", lambda: tasto(GIU), "Acquisti")
        passo("Tab: elenco", lambda: tasto(TAB), "Preventivo")
        passo("Giù: voce", lambda: tasto(GIU), "Ordine")
        passo("Tab: pulsante", lambda: tasto(TAB), "Invia, pulsante")
        passo("Tab: testo", lambda: tasto(TAB), "Note")
        passo("Giù: riga", lambda: tasto(GIU), "Seconda riga qui")
        passo("Destra: carattere", lambda: tasto(DESTRA), "e")
        passo("Ctrl+Destra: parola", lambda: (tasto(CTRL, su=False), tasto(DESTRA), tasto(CTRL, giu=False)), "riga")
        passo("Grillo+L: riga", lambda: (tasto(INS, su=False), tasto(ord("L")), tasto(INS, giu=False)), "Seconda riga qui")
        passo("Grillo+A: da qui", lambda: (tasto(INS, su=False), tasto(ord("A")), tasto(INS, giu=False)), "Terza")
        # Il cursore è prima di «riga»: Backspace toglie lo spazio, che non è appena stato scritto.
        passo("Backspace: carattere tolto", lambda: tasto(0x08), "spazio")
        passo("Tab: torna al campo", lambda: (tasto(TAB), time.sleep(0.05)), "campo di testo")
        passo("Lettera", lambda: tasto(ord("C")), "c")
        for c in "IAO":
            tasto(ord(c))
            time.sleep(0.12)
        passo("Parola", lambda: tasto(SPAZIO), "ciao")
        passo("Grillo+T: titolo", lambda: (tasto(INS, su=False), tasto(ord("T")), tasto(INS, giu=False)),
              "Prova del lettore")
        passo("Grillo+Tab: focus", lambda: (tasto(INS, su=False), tasto(TAB), tasto(INS, giu=False)),
              "Nome, campo di testo, ciao")
        if user32.GetForegroundWindow() != hwnd:
            raise RuntimeError("la finestra di prova ha perso il primo piano: prova interrotta")
        passo("Grillo+F12: ora", lambda: (tasto(INS, su=False), tasto(0x7B), tasto(INS, giu=False)), "Sono le")
        passo("Oggetto successivo", lambda: (tasto(INS, su=False), tasto(MAIUSC, su=False), tasto(DESTRA), tasto(MAIUSC, giu=False),
                                            tasto(INS, giu=False)), "Ricordami, casella di controllo")
        passo("Grillo+Invio: attiva", lambda: (tasto(INS, su=False), tasto(INVIO), tasto(INS, giu=False)), "non selezionata")

        def cerca():
            tasto(INS, su=False), tasto(CTRL, su=False), tasto(ord("F")), tasto(CTRL, giu=False), tasto(INS, giu=False)
            time.sleep(0.3)
            for c in "INV":
                tasto(ord(c))
                time.sleep(0.1)
            tasto(INVIO)

        passo("Cerca «inv»", cerca, "Invia, pulsante, 1 di 1")
        # Silenzio: una frase lunga, poi Ctrl
        tasto(INS, su=False), tasto(ord("1")), tasto(INS, giu=False)
        time.sleep(0.5)
        parlava = voce.parla()
        t0 = time.perf_counter()
        tasto(CTRL)
        # Il silenzio è quando non esce più audio: una frase ancora in sintesi non si sente, e dopo
        # Ctrl viene buttata.
        while voce.suona() and time.perf_counter() - t0 < 1:
            time.sleep(0.001)
        time.sleep(0.3)
        passi.append({"passo": "Ctrl: silenzio", "atteso": "tace", "detto": [], "ok": parlava and not voce.suona(),
                      "ms": (time.perf_counter() - t0) * 1000 - 300})
        esito["passi"] = passi
    except Exception as e:
        esito["errore"] = repr(e)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    parser.add_argument("--suona", action="store_true", help="con la voce vera invece che muto")
    parser.add_argument("--finestra", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--esito", metavar="FILE", help="scrive in FILE l'esito per passo")
    args = parser.parse_args()
    if args.finestra:  # il processo figlio: solo la finestra di prova
        from PySide6 import QtWidgets

        app = QtWidgets.QApplication([])
        w = finestra()
        w.show()
        sys.exit(app.exec())
    risultato: dict = {}

    def passi() -> list[dict]:
        return [{"nome": p["passo"], "ok": bool(p["ok"]), "detto": " | ".join(map(str, p["detto"]))}
                for p in risultato.get("passi", [])]

    try:
        prova(args, risultato)
    except BaseException as e:
        codice = esito.scrivi(args.esito, "lettore", esito.nomi_unici(passi()), esito.motivo(e))
        if isinstance(e, SystemExit) and e.code in (None, 0):  # finita a metà: non è riuscita
            sys.exit(codice)
        raise
    sys.exit(esito.scrivi(args.esito, "lettore", esito.nomi_unici(passi())))


def prova(args: argparse.Namespace, risultato: dict) -> None:
    logging.basicConfig(level=logging.WARNING)
    # Rete di sicurezza: questa prova tiene la tastiera. Se si pianta, dopo 60 secondi scrive dove
    # era ferma e chiude tutto, invece di lasciare un hook appeso.
    faulthandler.dump_traceback_later(60, exit=True)
    # La finestra sta in un altro processo, come le applicazioni vere: un lettore che interroga
    # con UI Automation una finestra del proprio processo si blocca insieme a lei.
    figlio = subprocess.Popen([sys.executable, __file__, "--finestra"])
    try:
        lettore = Lettore(voce=Voce(muta=not args.suona), anche_finti=True, con_ricevitori=False)
        if not lettore.pronto():
            sys.exit("Il lettore non è partito")
        hwnd, fine = 0, time.monotonic() + 15
        while not hwnd and time.monotonic() < fine:
            hwnd = user32.FindWindowW(None, TITOLO)
            time.sleep(0.05)
        if not hwnd:
            sys.exit("La finestra di prova non si è aperta")
        copione(lettore, hwnd, risultato)
        lettore.tasti.chiudi()
    finally:
        figlio.kill()
    if "errore" in risultato:
        sys.exit("Prova non riuscita: " + risultato["errore"])
    tempi, per_fase = [], {f: [] for f in FASI}
    for p in risultato["passi"]:
        ms = f"{p['ms']:.0f} ms" if p["ms"] is not None else "  -  "
        print(f"  {'ok ' if p['ok'] else 'NO '} {p['passo']:22s} {ms:>7s}  atteso «{p['atteso']}»"
              + ("" if p["ok"] else f"  detto {p['detto']}"))
        if p["ms"] is not None and p["passo"] != "Ctrl: silenzio":
            tempi.append(p["ms"])
        if p.get("fasi"):
            print("        " + "  ".join(f"{f} {v:.0f}" for f, v in p["fasi"].items() if v is not None))
            for f, v in p["fasi"].items():
                if v is not None:
                    per_fase[f].append(v)
    giusti = sum(p["ok"] for p in risultato["passi"])
    print(f"\n{giusti}/{len(risultato['passi'])} passi giusti. Dal tasto al primo suono"
          f"{'' if args.suona else ' (muto, senza la latenza delle casse)'}: mediana {statistics.median(tempi):.0f} ms, "
          f"p95 {percentile(tempi, 95):.0f} ms, massimo {max(tempi):.0f} ms")
    stampa_fasi(per_fase)


if __name__ == "__main__":
    main()
