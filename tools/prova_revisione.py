# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prova dal vivo della revisione dello schermo (Grillo+Maiuscolo+R) su una finestra fatta solo di pixel.

    .venv\\Scripts\\python tools\\prova_revisione.py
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

import esito  # noqa: E402

if __name__ == "__main__":
    esito.togli_vecchio(sys.argv[1:])  # prima di ciò che può rompersi: un esito vecchio non deve restare

user32 = ctypes.windll.user32
INS, MAIUSC, INVIO, ESC, GIU, FINE, INIZIO, SU = 0x2D, 0x10, 0x0D, 0x1B, 0x28, 0x23, 0x24, 0x26
TITOLO = "Prova revisione"

# (nome, x0, y0, x1, y1, scritta): quello che si disegna, e dove un clic conta come quell'elemento
DISEGNO = [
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


def finestra() -> None:
    import tkinter as tk

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    root = tk.Tk()
    root.title(TITOLO)
    root.geometry("460x270+200+200")
    tela = tk.Canvas(root, bg="white", highlightthickness=0)
    tela.pack(fill="both", expand=True)
    for nome, x0, y0, x1, y1, scritta in DISEGNO:
        if nome.startswith("campo"):
            tela.create_rectangle(x0, y0, x1, y1, outline="#555", width=1)
        elif nome in ("salva", "annulla", "stampa"):
            tela.create_rectangle(x0, y0, x1, y1, outline="#333", fill="#e8e8e8")
        elif nome == "casella":  # una casella spuntata, come in Windows 98
            tela.create_rectangle(x0, y0, x1, y1, outline="#333", fill="white")
            tela.create_line(x0 + 3, y0 + 8, x0 + 7, y1 - 4, x1 - 3, y0 + 4, width=2)
        elif nome == "icona":  # una stampante stilizzata, senza testo
            tela.create_rectangle(x0 + 4, y0 + 10, x1 - 4, y1 - 6, outline="#222", width=2)
            tela.create_rectangle(x0 + 9, y0 + 3, x1 - 9, y0 + 10, outline="#222", width=2)
            tela.create_line(x0 + 9, y1 - 10, x1 - 9, y1 - 10, width=2)
        if scritta:
            tela.create_text((x0 + x1) // 2 if nome in ("salva", "annulla", "stampa") else x0 + 2, (y0 + y1) // 2,
                             text=scritta, anchor="center" if nome in ("salva", "annulla", "stampa") else "w",
                             font=("Segoe UI", 13, "bold" if nome == "titolo" else "normal"))

    def clic(ev, quale: str) -> None:
        for nome, x0, y0, x1, y1, _ in DISEGNO:
            if x0 <= ev.x <= x1 and y0 <= ev.y <= y1:
                print(f"{quale} {nome}", flush=True)
                return
        print(f"{quale} niente {ev.x},{ev.y}", flush=True)

    tela.bind("<Button-1>", lambda ev: clic(ev, "CLIC"))
    tela.bind("<Double-Button-1>", lambda ev: clic(ev, "DOPPIO"))
    root.mainloop()


def tasto(vk: int, giu: bool = True, su: bool = True) -> None:
    if giu:
        user32.keybd_event(vk, 0, 0, 0)
    if su:
        user32.keybd_event(vk, 0, 2, 0)


def grillo(vk: int, maiusc: bool = False) -> None:
    tasto(INS, su=False)
    if maiusc:
        tasto(MAIUSC, su=False)
    tasto(vk)
    if maiusc:
        tasto(MAIUSC, giu=False)
    tasto(INS, giu=False)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    parser.add_argument("--finestra", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--esito", metavar="FILE", help="scrive in FILE l'esito per passo")
    args = parser.parse_args()
    if args.finestra:  # il processo figlio: solo la finestra di prova
        return finestra()
    fatti: list[tuple] = []

    def per_esito() -> list[dict]:
        return [{"nome": nome, "ok": bool(ok), "detto": " | ".join(detto) + ("  -> " + arrivato if arrivato else "")}
                for ok, nome, detto, arrivato in fatti]

    try:
        prova(fatti)
    except BaseException as e:
        codice = esito.scrivi(args.esito, "revisione", esito.nomi_unici(per_esito()), esito.motivo(e))
        if isinstance(e, SystemExit) and e.code in (None, 0):  # finita a metà: non è riuscita
            sys.exit(codice)
        raise
    sys.exit(esito.scrivi(args.esito, "revisione", esito.nomi_unici(per_esito())))


def prova(passi: list[tuple]) -> None:
    """Tutta la prova. In passi restano (ok, nome, detto, clic arrivato), anche se si interrompe."""
    logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")
    faulthandler.dump_traceback_later(90, exit=True)
    from grillo.lettore import Lettore
    from grillo.parlato import Voce
    from bench_lettore import in_primo_piano

    figlio = subprocess.Popen([sys.executable, __file__, "--finestra"], stdout=subprocess.PIPE, text=True)
    clic: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: [clic.put(r.strip()) for r in figlio.stdout], daemon=True).start()
    errore = ""
    try:
        lettore = Lettore(voce=Voce(muta=True), anche_finti=True, con_ricevitori=False)
        if not lettore.pronto():
            sys.exit("Il lettore non è partito")
        hwnd, fine = 0, time.monotonic() + 15
        while not hwnd and time.monotonic() < fine:
            hwnd = user32.FindWindowW(None, TITOLO)
            time.sleep(0.05)
        if not hwnd or not in_primo_piano(hwnd):
            sys.exit("La finestra di prova non è in primo piano (PC bloccato?)")
        user32.SetCursorPos(5, 5)  # lontano dalla finestra: niente suggerimenti aperti sopra
        time.sleep(0.5)
        voce = lettore.voce

        def passo(nome: str, azione, atteso: str, attesa: float = 0.6, clic_atteso: str = "") -> None:
            if user32.GetForegroundWindow() != hwnd:
                raise RuntimeError("la finestra di prova ha perso il primo piano")
            n = len(voce.detto)
            azione()
            fine = time.monotonic() + attesa
            detto = []
            while time.monotonic() < fine:
                time.sleep(0.05)
                detto = list(voce.detto)[n:]
                if atteso and any(atteso.lower() in d.lower() for d in detto):
                    break
            arrivato = ""
            if clic_atteso:
                try:
                    arrivato = clic.get(timeout=2)
                except queue.Empty:
                    arrivato = "(nessun clic)"
            ok = (not atteso or any(atteso.lower() in d.lower() for d in detto)) and \
                 (not clic_atteso or arrivato == clic_atteso)
            passi.append((ok, nome, detto, arrivato))

        passo("Grillo+Maiusc+R: entra", lambda: grillo(ord("R"), maiusc=True), "Revisione,", attesa=8)
        passo("primo elemento", lambda: None, "Scheda cliente")
        passo("Giù", lambda: tasto(GIU), "Codice")
        passo("Giù: il campo vuoto", lambda: tasto(GIU), "campo, dopo Codice")
        passo("Giù: riga dopo", lambda: tasto(GIU), "Città")
        passo("Lettera A", lambda: tasto(ord("A")), "Annulla, pulsante")
        passo("Su: Salva", lambda: tasto(SU), "Salva, pulsante")
        passo("Su: la casella", lambda: tasto(SU), "Cliente attivo, casella, selezionata")
        passo("Giù Giù: Annulla", lambda: (tasto(GIU), tasto(GIU)), "Annulla, pulsante")
        passo("Giù: l'icona", lambda: tasto(GIU), "icona, prima di Stampa")
        passo("Invio sull'icona", lambda: tasto(INVIO), "Clic su icona", clic_atteso="CLIC icona")
        time.sleep(0.4)
        passo("di nuovo dentro", lambda: grillo(ord("R"), maiusc=True), "Revisione,", attesa=8)
        passo("Lettera S", lambda: tasto(ord("S")), "Salva, pulsante")
        passo("Invio su Salva", lambda: tasto(INVIO), "Clic su Salva", clic_atteso="CLIC salva")
        time.sleep(0.4)
        passo("dentro, Fine", lambda: (grillo(ord("R"), maiusc=True), time.sleep(3), tasto(FINE)), "Stampa", attesa=8)
        passo("Esc", lambda: tasto(ESC), "Revisione chiusa")
        lettore.tasti.chiudi()
    except Exception as e:
        errore = repr(e)
    finally:
        figlio.kill()
    for ok, nome, detto, arrivato in passi:
        print(f"{'OK ' if ok else 'NO '} {nome:28} {' | '.join(detto)[:110]}{'  -> ' + arrivato if arrivato else ''}")
    print(f"{sum(p[0] for p in passi)}/{len(passi)} passi riusciti")
    if errore:
        sys.exit("Prova interrotta: " + errore)


if __name__ == "__main__":
    main()
