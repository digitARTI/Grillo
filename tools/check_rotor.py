# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Live test of touchpad mode, on Windows 11 with a precision touchpad.

    .venv\\Scripts\\python tools\\check_rotor.py

Opens a window with a button that counts clicks, puts the pointer on it and enters
touchpad mode (touchpad.Touchpad: Windows gestures off, mouse still, fingers from Raw Input).
By voice it asks to tap, rotate two fingers and scroll. It ends with Esc or after 60 seconds, and prints:
finger frames received, gestures recognized (gestures.Gestures) and clicks that reached the button.

Expected: clicks received = 0, frames received > 0, gestures recognized. If the frames are 0, Raw Input
stays silent with Windows gestures off: the project depends on this, it must be reported.

Safety: the Windows gestures are put back in the finally and, if the script is killed, from the
restore file at the next start of Grillo or of this script. The mouse unlocks by itself at the end of
the process (Windows removes the hook). It must not be launched with Grillo open.
"""

import ctypes
import logging
import os
import queue
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from grillo import touchpad  # noqa: E402
from grillo.gestures import Gestures  # noqa: E402

DURATION = 60.0
INSTRUCTIONS = ("Modalità touchpad accesa: il mouse è fermo. Tocca il pulsante col touchpad, anche due volte. "
              "Poi ruota due dita, scorri con un dito in su, in giù, a destra e a sinistra, e tocca con due dita. "
              "Esc per finire.")


def _windows_gestures() -> dict | None:
    p = touchpad._read_parameters()
    return {n: bool(getattr(p, n)) for n in touchpad.WINDOWS_GESTURES} if p else None


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    if touchpad.reset_if_needed():
        print("Gesti del touchpad rimessi da una prova precedente interrotta.")
    why = touchpad.available()
    if why:
        print(why)
        return 1
    before = _windows_gestures()
    print("Gesti di Windows prima:", before)

    try:
        from grillo.speech import Speaker
        voice = Speaker()
        voice._ready.wait(15)

        def say(text: str) -> None:
            print(text)
            voice.say(text, interrupt=False)
    except Exception as e:
        print(f"(senza voce: {e})")
        voice, say = None, print

    import tkinter as tk

    mouse_click = [0]
    root = tk.Tk()
    root.title("Prova del rotore")
    root.geometry("420x260+200+200")
    button = tk.Button(root, text="Clic arrivati: 0", font=("Segoe UI", 16))
    button.configure(command=lambda: (mouse_click.__setitem__(0, mouse_click[0] + 1),
                                        button.configure(text=f"Clic arrivati: {mouse_click[0]}")))
    button.pack(expand=True, fill="both", padx=30, pady=30)
    root.update()
    # The pointer on the button: a tap that turned into a click would end up there.
    ctypes.windll.user32.SetCursorPos(button.winfo_rootx() + button.winfo_width() // 2,
                                      button.winfo_rooty() + button.winfo_height() // 2)

    pending_queue: queue.Queue = queue.Queue()
    recognized: list[str] = []
    frames = [0, 0]  # frames received, the maximum of fingers seen together
    gestures = Gestures(lambda name: (recognized.append(name), print("Gesto:", name)))
    tp = touchpad.Touchpad(lambda d, t: pending_queue.put((d, t)), lambda: pending_queue.put(None))
    end = time.monotonic() + DURATION
    dropped = [False]

    def turn() -> None:
        try:
            while True:
                what = pending_queue.get_nowait()
                if what is None:
                    dropped[0] = True
                    root.quit()
                    return
                d, t = what
                frames[0] += 1
                frames[1] = max(frames[1], len(d))
                gestures.frame(d, t)
        except queue.Empty:
            pass
        gestures.timestamp(time.perf_counter())
        if ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000 or time.monotonic() > end:
            root.quit()
            return
        root.after(20, turn)

    try:
        tp.turn_on()
        print("Gesti di Windows durante la prova:", _windows_gestures())
        say(INSTRUCTIONS)
        root.after(20, turn)
        root.mainloop()
    finally:
        tp.turn_off()
        touchpad.reset_if_needed()
        after = _windows_gestures()
        try:
            root.destroy()
        except Exception:
            pass

    print()
    print("Quadri di dita ricevuti:", frames[0], "- dita insieme al massimo:", frames[1])
    print("Gesti riconosciuti:", recognized or "nessuno")
    print("Clic arrivati al pulsante:", mouse_click[0])
    print("Gesti di Windows dopo:", after, "(uguali a prima)" if after == before else "DIVERSI DA PRIMA!")
    if dropped[0]:
        print("ATTENZIONE: il thread del touchpad si è fermato da solo (vedi il diario sopra).")
    ok = mouse_click[0] == 0 and frames[0] > 0 and bool(recognized) and after == before
    if frames[0] == 0:
        print("ATTENZIONE: Raw Input non ha dato contatti con i gesti di Windows spenti. Va riferito.")
    print("ESITO:", "OK" if ok else "NON VA")
    if voice is not None:
        voice.say("Prova finita. " + ("Tutto bene." if ok else "Qualcosa non va: guarda il terminale."))
        voice.wait_for(4)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
