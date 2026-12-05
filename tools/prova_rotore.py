# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prova dal vivo della modalità touchpad, su Windows 11 con un touchpad di precisione.

    .venv\\Scripts\\python tools\\prova_rotore.py

Apre una finestra con un pulsante che conta i clic, ci mette sopra il puntatore ed entra in
modalità touchpad (touchpad.Touchpad: gesti di Windows spenti, mouse fermo, dita da Raw Input).
A voce chiede di toccare, ruotare due dita e scorrere. Finisce con Esc o dopo 60 secondi, e stampa:
quadri di dita ricevuti, gesti riconosciuti (gesti.Gesti) e clic arrivati al pulsante.

Atteso: clic arrivati = 0, quadri ricevuti > 0, gesti riconosciuti. Se i quadri sono 0, Raw Input
tace con i gesti di Windows spenti: il progetto dipende da questo, va riferito.

Sicurezza: i gesti di Windows si rimettono nel finally e, se lo script viene ucciso, dal file di
ripristino al prossimo avvio di Grillo o di questo script. Il mouse si sblocca da sé alla fine del
processo (Windows toglie l'hook). Non va lanciata con Grillo aperto.
"""

import ctypes
import logging
import os
import queue
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from grillo import touchpad  # noqa: E402
from grillo.gesti import Gesti  # noqa: E402

DURATA = 60.0
ISTRUZIONI = ("Modalità touchpad accesa: il mouse è fermo. Tocca il pulsante col touchpad, anche due volte. "
              "Poi ruota due dita, scorri con un dito in su, in giù, a destra e a sinistra, e tocca con due dita. "
              "Esc per finire.")


def _gesti_windows() -> dict | None:
    p = touchpad._leggi_parametri()
    return {n: bool(getattr(p, n)) for n in touchpad.GESTI_WINDOWS} if p else None


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    if touchpad.ripristina_se_serve():
        print("Gesti del touchpad rimessi da una prova precedente interrotta.")
    perche = touchpad.disponibile()
    if perche:
        print(perche)
        return 1
    prima = _gesti_windows()
    print("Gesti di Windows prima:", prima)

    try:
        from grillo.parlato import Voce
        voce = Voce()
        voce._pronta.wait(15)

        def di(testo: str) -> None:
            print(testo)
            voce.di(testo, interrompi=False)
    except Exception as e:
        print(f"(senza voce: {e})")
        voce, di = None, print

    import tkinter as tk

    clic = [0]
    root = tk.Tk()
    root.title("Prova del rotore")
    root.geometry("420x260+200+200")
    pulsante = tk.Button(root, text="Clic arrivati: 0", font=("Segoe UI", 16))
    pulsante.configure(command=lambda: (clic.__setitem__(0, clic[0] + 1),
                                        pulsante.configure(text=f"Clic arrivati: {clic[0]}")))
    pulsante.pack(expand=True, fill="both", padx=30, pady=30)
    root.update()
    # Il puntatore sul pulsante: un tocco che diventasse clic finirebbe lì.
    ctypes.windll.user32.SetCursorPos(pulsante.winfo_rootx() + pulsante.winfo_width() // 2,
                                      pulsante.winfo_rooty() + pulsante.winfo_height() // 2)

    coda: queue.Queue = queue.Queue()
    riconosciuti: list[str] = []
    quadri = [0, 0]  # quadri ricevuti, il massimo di dita viste insieme
    gesti = Gesti(lambda nome: (riconosciuti.append(nome), print("Gesto:", nome)))
    tp = touchpad.Touchpad(lambda d, t: coda.put((d, t)), lambda: coda.put(None))
    fine = time.monotonic() + DURATA
    caduto = [False]

    def giro() -> None:
        try:
            while True:
                cosa = coda.get_nowait()
                if cosa is None:
                    caduto[0] = True
                    root.quit()
                    return
                d, t = cosa
                quadri[0] += 1
                quadri[1] = max(quadri[1], len(d))
                gesti.quadro(d, t)
        except queue.Empty:
            pass
        gesti.tempo(time.perf_counter())
        if ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000 or time.monotonic() > fine:
            root.quit()
            return
        root.after(20, giro)

    try:
        tp.accendi()
        print("Gesti di Windows durante la prova:", _gesti_windows())
        di(ISTRUZIONI)
        root.after(20, giro)
        root.mainloop()
    finally:
        tp.spegni()
        touchpad.ripristina_se_serve()
        dopo = _gesti_windows()
        try:
            root.destroy()
        except Exception:
            pass

    print()
    print("Quadri di dita ricevuti:", quadri[0], "- dita insieme al massimo:", quadri[1])
    print("Gesti riconosciuti:", riconosciuti or "nessuno")
    print("Clic arrivati al pulsante:", clic[0])
    print("Gesti di Windows dopo:", dopo, "(uguali a prima)" if dopo == prima else "DIVERSI DA PRIMA!")
    if caduto[0]:
        print("ATTENZIONE: il thread del touchpad si è fermato da solo (vedi il diario sopra).")
    ok = clic[0] == 0 and quadri[0] > 0 and bool(riconosciuti) and dopo == prima
    if quadri[0] == 0:
        print("ATTENZIONE: Raw Input non ha dato contatti con i gesti di Windows spenti. Va riferito.")
    print("ESITO:", "OK" if ok else "NON VA")
    if voce is not None:
        voce.di("Prova finita. " + ("Tutto bene." if ok else "Qualcosa non va: guarda il terminale."))
        voce.aspetta(4)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
