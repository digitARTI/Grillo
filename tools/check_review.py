# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prova dal vivo della revisione dello schermo (Grillo+Maiuscolo+R) su una finestra fatta solo di pixel.

    .venv\\Scripts\\python tools\\check_review.py
    ... --esito FILE                                  in più scrive l'esito per passo in FILE (JSON)

Apre una finestra di prova disegnata su una tela (UI Automation non ci vede niente dentro: scritte,
un campo, pulsanti e un'icona sono solo pixel), la porta in primo piano e ci manda tasti veri: entra
in revisione, scorre, salta per lettera, clicca con Invio. La finestra dice quale elemento ha
ricevuto il clic. Per una ventina di secondi tastiera, mouse e primo piano sono occupati: non
toccare niente. A PC bloccato non funziona.
"""

import argparse
import ctypes
import faulthandler
import logging
import os
import queue
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

import outcome  # noqa: E402

if __name__ == "__main__":
    outcome.remove_old(sys.argv[1:])  # prima di ciò che può rompersi: un esito vecchio non deve restare

user32 = ctypes.windll.user32
INS, SHIFT, ENTER, ESC, DOWN, END, HOME, UP = 0x2D, 0x10, 0x0D, 0x1B, 0x28, 0x23, 0x24, 0x26
TITLE = "Prova revisione"

# (nome, x0, y0, x1, y1, scritta): quello che si disegna, e dove un clic conta come quell'elemento
DRAWING = [
    ("titolo", 20, 15, 300, 45, "Scheda cliente"),
    ("etichetta", 20, 70, 110, 95, "Codice"),
    ("campo", 120, 66, 330, 98, ""),
    ("etichetta2", 20, 120, 110, 145, "Città"),
    ("campo2", 120, 116, 330, 148, ""),
    ("casella", 20, 158, 36, 174, ""),
    ("attivo", 42, 155, 200, 177, "Cliente attivo"),
    ("salva", 20, 190, 120, 225, "Salva"),
    ("annulla", 140, 190, 250, 225, "Annulla"),
    ("icona", 290, 192, 320, 222, ""),
    ("stampa", 330, 190, 420, 225, "Stampa"),
]


def window() -> None:
    import tkinter as tk

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    root = tk.Tk()
    root.title(TITLE)
    root.geometry("460x270+200+200")
    canvas = tk.Canvas(root, bg="white", highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    for name, x0, y0, x1, y1, label in DRAWING:
        if name.startswith("campo"):
            canvas.create_rectangle(x0, y0, x1, y1, outline="#555", width=1)
        elif name in ("salva", "annulla", "stampa"):
            canvas.create_rectangle(x0, y0, x1, y1, outline="#333", fill="#e8e8e8")
        elif name == "casella":  # una casella spuntata, come in Windows 98
            canvas.create_rectangle(x0, y0, x1, y1, outline="#333", fill="white")
            canvas.create_line(x0 + 3, y0 + 8, x0 + 7, y1 - 4, x1 - 3, y0 + 4, width=2)
        elif name == "icona":  # una stampante stilizzata, senza testo
            canvas.create_rectangle(x0 + 4, y0 + 10, x1 - 4, y1 - 6, outline="#222", width=2)
            canvas.create_rectangle(x0 + 9, y0 + 3, x1 - 9, y0 + 10, outline="#222", width=2)
            canvas.create_line(x0 + 9, y1 - 10, x1 - 9, y1 - 10, width=2)
        if label:
            canvas.create_text((x0 + x1) // 2 if name in ("salva", "annulla", "stampa") else x0 + 2, (y0 + y1) // 2,
                             text=label, anchor="center" if name in ("salva", "annulla", "stampa") else "w",
                             font=("Segoe UI", 13, "bold" if name == "titolo" else "normal"))

    def mouse_click(ev, which_one: str) -> None:
        for name, x0, y0, x1, y1, _ in DRAWING:
            if x0 <= ev.x <= x1 and y0 <= ev.y <= y1:
                print(f"{which_one} {name}", flush=True)
                return
        print(f"{which_one} niente {ev.x},{ev.y}", flush=True)

    canvas.bind("<Button-1>", lambda ev: mouse_click(ev, "CLIC"))
    canvas.bind("<Double-Button-1>", lambda ev: mouse_click(ev, "DOPPIO"))
    root.mainloop()


def key(vk: int, down: bool = True, up: bool = True) -> None:
    if down:
        user32.keybd_event(vk, 0, 0, 0)
    if up:
        user32.keybd_event(vk, 0, 2, 0)


def grillo(vk: int, shift: bool = False) -> None:
    key(INS, up=False)
    if shift:
        key(SHIFT, up=False)
    key(vk)
    if shift:
        key(SHIFT, down=False)
    key(INS, down=False)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    parser.add_argument("--finestra", action="store_true", help=argparse.SUPPRESS, dest='window')
    parser.add_argument("--esito", metavar="FILE", help="scrive in FILE l'esito per passo", dest='outcome')
    args = parser.parse_args()
    if args.window:  # il processo figlio: solo la finestra di prova
        return window()
    done: list[tuple] = []

    def by_outcome() -> list[dict]:
        return [{"nome": name, "ok": bool(ok), "detto": " | ".join(spoken) + ("  -> " + arrived if arrived else "")}
                for ok, name, spoken, arrived in done]

    try:
        trial(done)
    except BaseException as e:
        code = outcome.write(args.outcome, "revisione", outcome.unique_names(by_outcome()), outcome.reason(e))
        if isinstance(e, SystemExit) and e.code in (None, 0):  # finita a metà: non è riuscita
            sys.exit(code)
        raise
    sys.exit(outcome.write(args.outcome, "revisione", outcome.unique_names(by_outcome())))


def trial(steps: list[tuple]) -> None:
    """Tutta la prova. In passi restano (ok, nome, detto, clic arrivato), anche se si interrompe."""
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    faulthandler.dump_traceback_later(90, exit=True)
    from grillo.reader import Reader
    from grillo.speech import Speaker
    from bench_reader import in_foreground

    child = subprocess.Popen([sys.executable, __file__, "--finestra"], stdout=subprocess.PIPE, text=True)
    mouse_click: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: [mouse_click.put(r.strip()) for r in child.stdout], daemon=True).start()
    error = ""
    try:
        reader = Reader(voice=Speaker(mute=True), also_injected=True, with_receivers=False)
        if not reader.ready_flag():
            sys.exit("Il lettore non è partito")
        hwnd, end = 0, time.monotonic() + 15
        while not hwnd and time.monotonic() < end:
            hwnd = user32.FindWindowW(None, TITLE)
            time.sleep(0.05)
        if not hwnd or not in_foreground(hwnd):
            sys.exit("La finestra di prova non è in primo piano (PC bloccato?)")
        user32.SetCursorPos(5, 5)  # lontano dalla finestra: niente suggerimenti aperti sopra
        time.sleep(0.5)
        voice = reader.voice

        def step(name: str, action, expected: str, wait: float = 0.6, expected_click: str = "") -> None:
            if user32.GetForegroundWindow() != hwnd:
                raise RuntimeError("la finestra di prova ha perso il primo piano")
            n = len(voice.spoken)
            action()
            end = time.monotonic() + wait
            spoken = []
            while time.monotonic() < end:
                time.sleep(0.05)
                spoken = list(voice.spoken)[n:]
                if expected and any(expected.lower() in d.lower() for d in spoken):
                    break
            arrived = ""
            if expected_click:
                try:
                    arrived = mouse_click.get(timeout=2)
                except queue.Empty:
                    arrived = "(nessun clic)"
            ok = (not expected or any(expected.lower() in d.lower() for d in spoken)) and \
                 (not expected_click or arrived == expected_click)
            steps.append((ok, name, spoken, arrived))

        step("Grillo+Maiusc+R: entra", lambda: grillo(ord("R"), shift=True), "Revisione,", wait=8)
        step("primo elemento", lambda: None, "Scheda cliente")
        step("Giù", lambda: key(DOWN), "Codice")
        step("Giù: il campo vuoto", lambda: key(DOWN), "campo, dopo Codice")
        step("Giù: riga dopo", lambda: key(DOWN), "Città")
        step("Lettera A", lambda: key(ord("A")), "Annulla, pulsante")
        step("Su: Salva", lambda: key(UP), "Salva, pulsante")
        step("Su: la casella", lambda: key(UP), "Cliente attivo, casella, selezionata")
        step("Giù Giù: Annulla", lambda: (key(DOWN), key(DOWN)), "Annulla, pulsante")
        step("Giù: l'icona", lambda: key(DOWN), "icona, prima di Stampa")
        step("Invio sull'icona", lambda: key(ENTER), "Clic su icona", expected_click="CLIC icona")
        time.sleep(0.4)
        step("di nuovo dentro", lambda: grillo(ord("R"), shift=True), "Revisione,", wait=8)
        step("Lettera S", lambda: key(ord("S")), "Salva, pulsante")
        step("Invio su Salva", lambda: key(ENTER), "Clic su Salva", expected_click="CLIC salva")
        time.sleep(0.4)
        step("dentro, Fine", lambda: (grillo(ord("R"), shift=True), time.sleep(3), key(END)), "Stampa", wait=8)
        step("Esc", lambda: key(ESC), "Revisione chiusa")
        reader.keys.close()
    except Exception as e:
        error = repr(e)
    finally:
        child.kill()
    for ok, name, spoken, arrived in steps:
        print(f"{'OK ' if ok else 'NO '} {name:28} {' | '.join(spoken)[:110]}{'  -> ' + arrived if arrived else ''}")
    print(f"{sum(p[0] for p in steps)}/{len(steps)} passi riusciti")
    if error:
        sys.exit("Prova interrotta: " + error)


if __name__ == "__main__":
    main()
