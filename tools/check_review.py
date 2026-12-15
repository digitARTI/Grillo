# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Live test of the screen review (Grillo+Shift+R) on a window made only of pixels.

    .venv\\Scripts\\python tools\\check_review.py
    ... --outcome FILE                                  also writes the outcome per step to FILE (JSON)

Opens a test window drawn on a canvas (UI Automation sees nothing inside: texts,
a field, buttons and an icon are only pixels), brings it to the foreground and sends it real keys: it enters
review, scrolls, jumps by letter, clicks with Enter. The window says which element
received the click. For about twenty seconds keyboard, mouse and foreground are busy: touch
nothing. It does not work with the PC locked.
"""

import argparse

from cliflags import add_flag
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
    outcome.remove_old(sys.argv[1:])  # before anything that can break: an old outcome must not stay

user32 = ctypes.windll.user32
INS, SHIFT, ENTER, ESC, DOWN, END, HOME, UP = 0x2D, 0x10, 0x0D, 0x1B, 0x28, 0x23, 0x24, 0x26
TITLE = "Prova revisione"

# (name, x0, y0, x1, y1, text): what is drawn, and where a click counts as that element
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
        elif name == "casella":  # a ticked checkbox, as in Windows 98
            canvas.create_rectangle(x0, y0, x1, y1, outline="#333", fill="white")
            canvas.create_line(x0 + 3, y0 + 8, x0 + 7, y1 - 4, x1 - 3, y0 + 4, width=2)
        elif name == "icona":  # a stylized printer, with no text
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
        print(f"{which_one} nothing {ev.x},{ev.y}", flush=True)

    canvas.bind("<Button-1>", lambda ev: mouse_click(ev, "CLIC"))
    canvas.bind("<Double-Button-1>", lambda ev: mouse_click(ev, "DOPPIO"))
    root.mainloop()


# Keys that exist twice on the keyboard: without the "extended" flag Windows takes them for the numeric keypad, and
# with Num Lock on it lifts Shift for them, so Shift + arrow moves the cursor without selecting (see bench_system_apps).
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B}


def key(vk: int, down: bool = True, up: bool = True) -> None:
    flag = 1 if vk in EXTENDED else 0  # KEYEVENTF_EXTENDEDKEY, as a real keyboard sends them
    if down:
        user32.keybd_event(vk, 0, flag, 0)
    if up:
        user32.keybd_event(vk, 0, flag | 2, 0)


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
    add_flag(parser, "--window", "--finestra", action="store_true", help=argparse.SUPPRESS, dest='window')
    add_flag(parser, "--outcome", "--esito", metavar="FILE", help="write the outcome per step to FILE", dest='outcome')
    args = parser.parse_args()
    if args.window:  # the child process: only the test window
        return window()
    done: list[tuple] = []

    def by_outcome() -> list[dict]:
        return [{"nome": name, "ok": bool(ok), "detto": " | ".join(spoken) + ("  -> " + arrived if arrived else "")}
                for ok, name, spoken, arrived in done]

    try:
        trial(done)
    except BaseException as e:
        code = outcome.write(args.outcome, "revisione", outcome.unique_names(by_outcome()), outcome.reason(e))
        if isinstance(e, SystemExit) and e.code in (None, 0):  # ended halfway: it did not succeed
            sys.exit(code)
        raise
    sys.exit(outcome.write(args.outcome, "revisione", outcome.unique_names(by_outcome())))


def trial(steps: list[tuple]) -> None:
    """The whole test. Steps keeps (ok, name, said, click received), even if it is interrupted."""
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    faulthandler.dump_traceback_later(90, exit=True)
    from grillo.reader import Reader
    from grillo.speech import Speaker
    from bench_reader import in_foreground

    child = subprocess.Popen([sys.executable, __file__, "--window"], stdout=subprocess.PIPE, text=True)
    mouse_click: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: [mouse_click.put(r.strip()) for r in child.stdout], daemon=True).start()
    error = ""
    try:
        reader = Reader(voice=Speaker(mute=True), also_injected=True, with_receivers=False)
        if not reader.ready_flag():
            sys.exit("The reader did not start")
        hwnd, end = 0, time.monotonic() + 15
        while not hwnd and time.monotonic() < end:
            hwnd = user32.FindWindowW(None, TITLE)
            time.sleep(0.05)
        if not hwnd or not in_foreground(hwnd):
            sys.exit("The test window is not in the foreground (PC locked?)")
        user32.SetCursorPos(5, 5)  # away from the window: no tooltips open over it
        time.sleep(0.5)
        voice = reader.voice

        def step(name: str, action, expected: str, wait: float = 0.6, expected_click: str = "") -> None:
            if user32.GetForegroundWindow() != hwnd:
                raise RuntimeError("the test window lost the foreground")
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
                    arrived = "(no click)"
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
    print(f"{sum(p[0] for p in steps)}/{len(steps)} steps succeeded")
    if error:
        sys.exit("Test interrupted: " + error)


if __name__ == "__main__":
    main()
