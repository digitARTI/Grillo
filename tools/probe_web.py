# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Sonda per la Fase C: cosa espone UI Automation di una pagina web in Edge e in Chrome, e quanto costa.

    .venv\\Scripts\\python tools\\probe_web.py            tutti e due i browser
    .venv\\Scripts\\python tools\\probe_web.py edge       uno solo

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

from grillo import events  # noqa: E402  (prima di tutto: imposta COM multithread)
from grillo.reader import reader_present  # noqa: E402

from bench_reader_app import BROWSER, WEB_PAGE as PAGE, open_page as open_, big_page  # noqa: E402

# Oltre a quelle del lettore: ruolo e proprietà ARIA, livello del titolo, punto di riferimento,
# livello, raggiungibile con Tab, riga e colonna della cella, righe e colonne della tabella.
EXTRA = {"aria": 30101, "aria_prop": 30102, "titolo": 30173, "riferimento": 30157, "riferimento_nome": 30158,
          "livello": 30154, "tab": 30009, "riga": 30064, "colonna": 30065, "ha_cella": 30029,
          "righe": 30062, "colonne": 30063, "ha_griglia": 30026, "fuori": 30022, "controllo": 30016}


def request(u):
    r = u.CreateCacheRequest()
    for pid in list(events.PROPERTIES.values()) + list(EXTRA.values()):
        try:
            r.AddProperty(pid)
        except Exception as e:
            print(f"  proprietà {pid} rifiutata: {e}")
    return r


def document(u, hwnd: int, seconds: float = 8.0):
    """Il documento della pagina, quando ha dentro qualcosa (i browser accendono l'accessibilità
    alla prima domanda di un client, non prima)."""
    end, t0 = time.monotonic() + seconds, time.perf_counter()
    cond = u.CreatePropertyCondition(30003, 50030)
    while time.monotonic() < end:
        try:
            doc = u.ElementFromHandle(hwnd).FindFirst(4, cond)
            if doc and u.RawViewWalker.GetFirstChildElement(doc):
                return doc, (time.perf_counter() - t0) * 1000
        except Exception:
            pass
        time.sleep(0.1)
    return None, 0.0


def read(u, doc, r, vision) -> tuple[list, float]:
    t0 = time.perf_counter()
    found_ones = doc.FindAllBuildCache(4, vision, r)
    lines = []
    for i in range(found_ones.Length):
        el = found_ones.GetElement(i)
        d = {}
        for name, pid in {**events.PROPERTIES, **EXTRA}.items():
            try:
                d[name] = el.GetCachedPropertyValue(pid)
            except Exception:
                d[name] = "?"
        lines.append(d)
    return lines, (time.perf_counter() - t0) * 1000


def probe(which_one: str, folder: str) -> None:
    exe = next((e for e in BROWSER[which_one] if os.path.exists(e)), "")
    print(f"\n===== {which_one}: {exe or 'non trovato'}")
    if not exe:
        return
    u = events.uia()
    r = request(u)
    folder = os.path.join(folder, which_one)
    os.mkdir(folder)
    for name, html, title, everything in (("piccola.html", PAGE, "Grillo pagina di prova", True),
                                      ("grande.html", big_page(), "Grillo pagina grande", False)):
        child, hwnd = open_(exe, folder, name, html, title)
        try:
            if not hwnd:
                print(f"  {name}: la finestra non si è aperta")
                continue
            time.sleep(1.5)
            doc, ms = document(u, hwnd)
            if doc is None:
                print(f"  {name}: nessun documento con contenuto sotto la finestra")
                continue
            print(f"  {name}: documento pronto dopo {ms:.0f} ms dalla prima domanda")
            for label, vision in (("controlli", u.ControlViewCondition), ("contenuto", u.ContentViewCondition),
                                     ("tutto", u.RawViewCondition)):
                times = []
                for _ in range(3):
                    lines, ms = read(u, doc, r, vision)
                    times.append(ms)
                print(f"  {name} vista «{label}»: {len(lines)} elementi, {min(times):.0f}-{max(times):.0f} ms")
                if everything and label == "controlli":
                    for d in lines:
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
            child.kill()


def main() -> None:
    which = [a for a in sys.argv[1:] if a in BROWSER] or list(BROWSER)
    before = reader_present(True)
    folder = tempfile.mkdtemp(prefix="grillo_sonda_")
    try:
        for q in which:
            probe(q, folder)
    finally:
        reader_present(before)
        time.sleep(0.5)
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()
