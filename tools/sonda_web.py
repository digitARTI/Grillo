# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Sonda per la Fase C: cosa espone UI Automation di una pagina web in Edge e in Chrome, e quanto costa.

    .venv\\Scripts\\python tools\\sonda_web.py            tutti e due i browser
    .venv\\Scripts\\python tools\\sonda_web.py edge       uno solo

Non manda tasti. Apre una pagina piccola (titoli, collegamenti, modulo, tabella, punti di
riferimento) e una grande (circa 2000 elementi) in una finestra a sé con un profilo temporaneo,
legge l'albero sotto il documento e stampa cosa c'è e in quanti millisecondi.
"""

import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from grillo import eventi  # noqa: E402  (prima di tutto: imposta COM multithread)
from grillo.lettore import lettore_presente  # noqa: E402

from bench_lettore_app import BROWSER, PAGINA_WEB as PAGINA, apri_pagina as apri, pagina_grande  # noqa: E402

# Oltre a quelle del lettore: ruolo e proprietà ARIA, livello del titolo, punto di riferimento,
# livello, raggiungibile con Tab, riga e colonna della cella, righe e colonne della tabella.
IN_PIU = {"aria": 30101, "aria_prop": 30102, "titolo": 30173, "riferimento": 30157, "riferimento_nome": 30158,
          "livello": 30154, "tab": 30009, "riga": 30064, "colonna": 30065, "ha_cella": 30029,
          "righe": 30062, "colonne": 30063, "ha_griglia": 30026, "fuori": 30022, "controllo": 30016}


def richiesta(u):
    r = u.CreateCacheRequest()
    for pid in list(eventi.PROPRIETA.values()) + list(IN_PIU.values()):
        try:
            r.AddProperty(pid)
        except Exception as e:
            print(f"  proprietà {pid} rifiutata: {e}")
    return r


def documento(u, hwnd: int, secondi: float = 8.0):
    """Il documento della pagina, quando ha dentro qualcosa (i browser accendono l'accessibilità
    alla prima domanda di un client, non prima)."""
    fine, t0 = time.monotonic() + secondi, time.perf_counter()
    cond = u.CreatePropertyCondition(30003, 50030)
    while time.monotonic() < fine:
        try:
            doc = u.ElementFromHandle(hwnd).FindFirst(4, cond)
            if doc and u.RawViewWalker.GetFirstChildElement(doc):
                return doc, (time.perf_counter() - t0) * 1000
        except Exception:
            pass
        time.sleep(0.1)
    return None, 0.0


def leggi(u, doc, r, vista) -> tuple[list, float]:
    t0 = time.perf_counter()
    trovati = doc.FindAllBuildCache(4, vista, r)
    righe = []
    for i in range(trovati.Length):
        el = trovati.GetElement(i)
        d = {}
        for nome, pid in {**eventi.PROPRIETA, **IN_PIU}.items():
            try:
                d[nome] = el.GetCachedPropertyValue(pid)
            except Exception:
                d[nome] = "?"
        righe.append(d)
    return righe, (time.perf_counter() - t0) * 1000


def sonda(quale: str, cartella: str) -> None:
    exe = next((e for e in BROWSER[quale] if os.path.exists(e)), "")
    print(f"\n===== {quale}: {exe or 'non trovato'}")
    if not exe:
        return
    u = eventi.uia()
    r = richiesta(u)
    cartella = os.path.join(cartella, quale)
    os.mkdir(cartella)
    for nome, html, titolo, tutto in (("piccola.html", PAGINA, "Grillo pagina di prova", True),
                                      ("grande.html", pagina_grande(), "Grillo pagina grande", False)):
        figlio, hwnd = apri(exe, cartella, nome, html, titolo)
        try:
            if not hwnd:
                print(f"  {nome}: la finestra non si è aperta")
                continue
            time.sleep(1.5)
            doc, ms = documento(u, hwnd)
            if doc is None:
                print(f"  {nome}: nessun documento con contenuto sotto la finestra")
                continue
            print(f"  {nome}: documento pronto dopo {ms:.0f} ms dalla prima domanda")
            for etichetta, vista in (("controlli", u.ControlViewCondition), ("contenuto", u.ContentViewCondition),
                                     ("tutto", u.RawViewCondition)):
                tempi = []
                for _ in range(3):
                    righe, ms = leggi(u, doc, r, vista)
                    tempi.append(ms)
                print(f"  {nome} vista «{etichetta}»: {len(righe)} elementi, {min(tempi):.0f}-{max(tempi):.0f} ms")
                if tutto and etichetta == "controlli":
                    for d in righe:
                        extra = {k: d[k] for k in ("aria", "aria_prop", "titolo", "riferimento", "riferimento_nome",
                                                   "livello", "riga", "colonna", "righe", "colonne")
                                 if d[k] not in (None, "", 0, "?")}
                        if d["ha_cella"] is not True:
                            extra.pop("riga", None), extra.pop("colonna", None)
                        print(f"    {d['tipo']} {str(d['tipo_locale']):22s} {str(d['nome'])[:40]!r:44s} "
                              f"tab={int(bool(d['tab']))} {extra}")
        finally:
            import win32gui

            if hwnd:
                win32gui.PostMessage(hwnd, 0x0010, 0, 0)
            time.sleep(0.8)
            figlio.kill()


def main() -> None:
    quali = [a for a in sys.argv[1:] if a in BROWSER] or list(BROWSER)
    prima = lettore_presente(True)
    cartella = tempfile.mkdtemp(prefix="grillo_sonda_")
    try:
        for q in quali:
            sonda(q, cartella)
    finally:
        lettore_presente(prima)
        time.sleep(0.5)
        shutil.rmtree(cartella, ignore_errors=True)


if __name__ == "__main__":
    main()
