# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prova dal vivo del lettore di schermo: cosa dice e dopo quanto dal tasto.

    .venv\\Scripts\\python tools\\bench_reader.py            muto: misura fino alla consegna dell'audio
    .venv\\Scripts\\python tools\\bench_reader.py --suona    con la voce vera (aggiunge la latenza delle casse)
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

import outcome  # noqa: E402

if __name__ == "__main__":
    outcome.remove_old(sys.argv[1:])  # prima di ciò che può rompersi: un esito vecchio non deve restare

from grillo.reader import Reader  # noqa: E402
from grillo.speech import STAGES, Speaker  # noqa: E402

user32 = ctypes.windll.user32
TAB, SPACE, INS, CTRL, DOWN, RIGHT, SHIFT, ENTER = 0x09, 0x20, 0x2D, 0x11, 0x28, 0x27, 0x10, 0x0D
TITLE = "Prova del lettore"
PAUSE = 0.6  # tra un tasto e l'altro: abbastanza perché la frase parta


def percentile(values: list[float], p: float) -> float:
    """Il valore sotto cui sta il p per cento dei casi (il più vicino, senza interpolare)."""
    ordered = sorted(values)
    return ordered[max(0, round(len(ordered) * p / 100) - 1)]


def print_phases(by_phase: dict[str, list[float]]) -> None:
    """Dove va il tempo, fase per fase (vedi grillo.speech.STAGES). Una fase che manca in un passo
    (l'eco di un tasto non aspetta eventi di Windows) non conta in quella riga."""
    print(f"\n  {'fase':12s} {'passi':>5s} {'p50':>6s} {'p95':>6s} {'p99':>6s} {'max':>6s}   (ms)")
    for f, v in by_phase.items():
        if v:
            print(f"  {f:12s} {len(v):5d} {percentile(v, 50):6.1f} {percentile(v, 95):6.1f} "
                  f"{percentile(v, 99):6.1f} {max(v):6.1f}")


def key(vk: int, down: bool = True, up: bool = True) -> None:
    if down:
        user32.keybd_event(vk, 0, 0, 0)
    if up:
        user32.keybd_event(vk, 0, 2, 0)


def window():
    # Qt solo nel processo della finestra: caricarlo in quello del lettore inizializza COM sul thread
    # principale in un modo che blocca le iscrizioni agli eventi di UI Automation.
    from PySide6 import QtWidgets

    w = QtWidgets.QWidget()
    w.setWindowTitle(TITLE)
    lay = QtWidgets.QVBoxLayout(w)
    name = QtWidgets.QLineEdit()
    name.setAccessibleName("Nome")
    remember = QtWidgets.QCheckBox("Ricordami")
    choice = QtWidgets.QComboBox()
    choice.setAccessibleName("Reparto")
    choice.addItems(["Vendite", "Acquisti", "Magazzino"])
    listing = QtWidgets.QListWidget()
    listing.setAccessibleName("Documenti")
    listing.addItems(["Preventivo", "Ordine", "Fattura"])
    send = QtWidgets.QPushButton("Invia")
    off = QtWidgets.QPushButton("Elimina")
    off.setEnabled(False)  # Tab lo salta: dal pulsante Invia si torna al campo
    note = QtWidgets.QPlainTextEdit(chr(10).join(("Prima riga", "Seconda riga qui", "Terza")))
    note.setAccessibleName("Note")
    note.setTabChangesFocus(True)
    for x in (name, remember, choice, listing, send, off, note):
        lay.addWidget(x)
    w.resize(360, 460)
    return w


def in_foreground(hwnd: int) -> bool:
    if user32.GetForegroundWindow() == hwnd:
        return True
    # Windows concede il primo piano a chi ha appena mandato un tasto. Prima un tasto che non fa
    # niente; Alt solo se non basta, perché accende la barra dei menu della finestra che lo riceve.
    for vk in (0xE8, 0x12):
        key(vk)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.4)
        if user32.GetForegroundWindow() == hwnd:
            return True
    return False


def script(reader: Reader, hwnd: int, outcome: dict) -> None:
    try:
        if not in_foreground(hwnd):
            outcome["errore"] = "la finestra di prova non è andata in primo piano (PC bloccato?)"
            return
        voice, steps = reader.voice, []
        outcome["passi"] = steps  # anche se la prova si interrompe, i passi fatti restano

        def step(name: str, action, expected: str) -> None:
            voice.wait_for(4)
            if user32.GetForegroundWindow() != hwnd:
                # Qualcuno sta usando il PC: i tasti finirebbero nella sua finestra.
                raise RuntimeError("la finestra di prova ha perso il primo piano: prova interrotta")
            n_spoken, n_measures, n_phases = len(voice.spoken), len(voice.measures), len(voice.phases)
            action()
            time.sleep(PAUSE)
            spoken = list(voice.spoken)[n_spoken:]
            ms = [m for _, m in list(voice.measures)[n_measures:]]
            phases = [f for _, f in list(voice.phases)[n_phases:]]
            steps.append({"passo": name, "atteso": expected, "detto": spoken, "ms": ms[0] if ms else None,
                          "fasi": phases[0] if phases else None,
                          "ok": any(expected.lower() in d.lower() for d in spoken)})

        time.sleep(0.5)
        step("Tab: casella", lambda: key(TAB), "Ricordami, casella di controllo, non selezionata")
        step("Spazio: spunta", lambda: key(SPACE), "selezionata")
        step("Tab: combinata", lambda: key(TAB), "Reparto, casella combinata")
        step("Giù: valore", lambda: key(DOWN), "Acquisti")
        step("Tab: elenco", lambda: key(TAB), "Preventivo")
        step("Giù: voce", lambda: key(DOWN), "Ordine")
        step("Tab: pulsante", lambda: key(TAB), "Invia, pulsante")
        step("Tab: testo", lambda: key(TAB), "Note")
        step("Giù: riga", lambda: key(DOWN), "Seconda riga qui")
        step("Destra: carattere", lambda: key(RIGHT), "e")
        step("Ctrl+Destra: parola", lambda: (key(CTRL, up=False), key(RIGHT), key(CTRL, down=False)), "riga")
        step("Grillo+L: riga", lambda: (key(INS, up=False), key(ord("L")), key(INS, down=False)), "Seconda riga qui")
        step("Grillo+A: da qui", lambda: (key(INS, up=False), key(ord("A")), key(INS, down=False)), "Terza")
        # Il cursore è prima di «riga»: Backspace toglie lo spazio, che non è appena stato scritto.
        step("Backspace: carattere tolto", lambda: key(0x08), "spazio")
        step("Tab: torna al campo", lambda: (key(TAB), time.sleep(0.05)), "campo di testo")
        step("Lettera", lambda: key(ord("C")), "c")
        for c in "IAO":
            key(ord(c))
            time.sleep(0.12)
        step("Parola", lambda: key(SPACE), "ciao")
        step("Grillo+T: titolo", lambda: (key(INS, up=False), key(ord("T")), key(INS, down=False)),
              "Prova del lettore")
        step("Grillo+Tab: focus", lambda: (key(INS, up=False), key(TAB), key(INS, down=False)),
              "Nome, campo di testo, ciao")
        if user32.GetForegroundWindow() != hwnd:
            raise RuntimeError("la finestra di prova ha perso il primo piano: prova interrotta")
        step("Grillo+F12: ora", lambda: (key(INS, up=False), key(0x7B), key(INS, down=False)), "Sono le")
        step("Oggetto successivo", lambda: (key(INS, up=False), key(SHIFT, up=False), key(RIGHT), key(SHIFT, down=False),
                                            key(INS, down=False)), "Ricordami, casella di controllo")
        step("Grillo+Invio: attiva", lambda: (key(INS, up=False), key(ENTER), key(INS, down=False)), "non selezionata")

        def find():
            key(INS, up=False), key(CTRL, up=False), key(ord("F")), key(CTRL, down=False), key(INS, down=False)
            time.sleep(0.3)
            for c in "INV":
                key(ord(c))
                time.sleep(0.1)
            key(ENTER)

        step("Cerca «inv»", find, "Invia, pulsante, 1 di 1")
        # Silenzio: una frase lunga, poi Ctrl
        key(INS, up=False), key(ord("1")), key(INS, down=False)
        time.sleep(0.5)
        was_speaking = voice.speak()
        t0 = time.perf_counter()
        key(CTRL)
        # Il silenzio è quando non esce più audio: una frase ancora in sintesi non si sente, e dopo
        # Ctrl viene buttata.
        while voice.play() and time.perf_counter() - t0 < 1:
            time.sleep(0.001)
        time.sleep(0.3)
        steps.append({"passo": "Ctrl: silenzio", "atteso": "tace", "detto": [], "ok": was_speaking and not voice.play(),
                      "ms": (time.perf_counter() - t0) * 1000 - 300})
        outcome["passi"] = steps
    except Exception as e:
        outcome["errore"] = repr(e)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    parser.add_argument("--suona", action="store_true", help="con la voce vera invece che muto", dest='play')
    parser.add_argument("--finestra", action="store_true", help=argparse.SUPPRESS, dest='window')
    parser.add_argument("--esito", metavar="FILE", help="scrive in FILE l'esito per passo", dest='outcome')
    args = parser.parse_args()
    if args.window:  # il processo figlio: solo la finestra di prova
        from PySide6 import QtWidgets

        app = QtWidgets.QApplication([])
        w = window()
        w.show()
        sys.exit(app.exec())
    result: dict = {}

    def steps() -> list[dict]:
        return [{"nome": p["passo"], "ok": bool(p["ok"]), "detto": " | ".join(map(str, p["detto"]))}
                for p in result.get("passi", [])]

    try:
        trial(args, result)
    except BaseException as e:
        code = outcome.write(args.outcome, "lettore", outcome.unique_names(steps()), outcome.reason(e))
        if isinstance(e, SystemExit) and e.code in (None, 0):  # finita a metà: non è riuscita
            sys.exit(code)
        raise
    sys.exit(outcome.write(args.outcome, "lettore", outcome.unique_names(steps())))


def trial(args: argparse.Namespace, result: dict) -> None:
    logging.basicConfig(level=logging.WARNING)
    # Rete di sicurezza: questa prova tiene la tastiera. Se si pianta, dopo 60 secondi scrive dove
    # era ferma e chiude tutto, invece di lasciare un hook appeso.
    faulthandler.dump_traceback_later(60, exit=True)
    # La finestra sta in un altro processo, come le applicazioni vere: un lettore che interroga
    # con UI Automation una finestra del proprio processo si blocca insieme a lei.
    child = subprocess.Popen([sys.executable, __file__, "--finestra"])
    try:
        reader = Reader(voice=Speaker(mute=not args.play), also_injected=True, with_receivers=False)
        if not reader.ready_flag():
            sys.exit("Il lettore non è partito")
        hwnd, end = 0, time.monotonic() + 15
        while not hwnd and time.monotonic() < end:
            hwnd = user32.FindWindowW(None, TITLE)
            time.sleep(0.05)
        if not hwnd:
            sys.exit("La finestra di prova non si è aperta")
        script(reader, hwnd, result)
        reader.keys.close()
    finally:
        child.kill()
    if "errore" in result:
        sys.exit("Prova non riuscita: " + result["errore"])
    times, by_phase = [], {f: [] for f in STAGES}
    for p in result["passi"]:
        ms = f"{p['ms']:.0f} ms" if p["ms"] is not None else "  -  "
        print(f"  {'ok ' if p['ok'] else 'NO '} {p['passo']:22s} {ms:>7s}  atteso «{p['atteso']}»"
              + ("" if p["ok"] else f"  detto {p['detto']}"))
        if p["ms"] is not None and p["passo"] != "Ctrl: silenzio":
            times.append(p["ms"])
        if p.get("fasi"):
            print("        " + "  ".join(f"{f} {v:.0f}" for f, v in p["fasi"].items() if v is not None))
            for f, v in p["fasi"].items():
                if v is not None:
                    by_phase[f].append(v)
    correct_total = sum(p["ok"] for p in result["passi"])
    print(f"\n{correct_total}/{len(result['passi'])} passi giusti. Dal tasto al primo suono"
          f"{'' if args.play else ' (muto, senza la latenza delle casse)'}: mediana {statistics.median(times):.0f} ms, "
          f"p95 {percentile(times, 95):.0f} ms, massimo {max(times):.0f} ms")
    print_phases(by_phase)


if __name__ == "__main__":
    main()
