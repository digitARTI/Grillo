# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Quanto ci mette il lettore a leggere una pagina grande, senza tasti: la lettura in un passo
(web.costruisci, com'era) contro quella in due passi di web.Pagina, in Edge e in Chrome.

    .venv\\Scripts\\python tools\\misura_pagina.py                tutti e due i browser, 5 giri
    .venv\\Scripts\\python tools\\misura_pagina.py chrome -n 8    uno solo, 8 giri

Apre la pagina grande di bench_lettore_app (circa 2000 elementi) ogni volta in una finestra nuova
con un profilo temporaneo, come il banco: la prima lettura di una pagina è la più cara. Alterna i
giri vecchio/nuovo perché il PC può avere altro da fare intanto (altre prove, altri agenti). Non
manda tasti; la finestra del browser va in primo piano per un attimo quando si apre.

Controlla anche, senza tasti, che:
- l'indice finale dei due passi sia uguale (stesse voci, nello stesso ordine) a una lettura unica
  della stessa pagina, e che l'indice del primo passo ne sia l'inizio;
- su una pagina corta il primo passo legga tutto e basti (stesso indice della lettura unica);
- con l'indice parziale i tasti rispondano, e un tasto arrivato in fondo aspetti il resto e poi
  vada al posto giusto, con il cursore che resta sullo stesso elemento quando arriva tutta la pagina.

Il numero che il banco confronta con un secondo è indice.ms: con due passi è il primo (quando i
tasti funzionano); indice.ms_tutto è la pagina intera.
"""

import argparse
import ctypes
import os
import queue
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from grillo import eventi  # noqa: E402  (prima di tutto: imposta COM multithread)
from grillo import web  # noqa: E402
from grillo.tasti import VK  # noqa: E402

from bench_lettore_app import BROWSER, PAGINA_WEB, pagina_grande, trova  # noqa: E402

RUOLI = {50005: "collegamento", 50000: "pulsante", 50004: "campo di testo", 50002: "casella di controllo",
         50003: "casella combinata", 50006: "immagine", 50036: "tabella"}
CAMPI = ("rid", "nome", "tipo", "livello", "rif", "aria", "tab")


class VoceFinta:
    def __init__(self):
        self.detto: list[str] = []

    def di(self, testo: str, interrompi: bool = True, da: float | None = None, scritto: bool = False) -> None:
        self.detto.append(testo)

    def parla(self) -> bool:
        return False


class TastiFinti:
    rapidi = None


class Davanti:
    """Al posto di web.user32: la finestra di prova è «in primo piano» anche se Windows non gliel'ha
    data (portarcela vorrebbe un tasto finto). Il resto va al vero user32."""

    def __init__(self, vero):
        self.vero, self.hwnd = vero, 0

    def GetForegroundWindow(self):
        return self.hwnd

    def __getattr__(self, nome):
        return getattr(self.vero, nome)


def apri(exe: str, cartella: str, k: int, html: str, titolo: str):
    """Una finestra nuova con un profilo nuovo (lo stesso profilo passerebbe la pagina al processo
    di prima, magari ancora in chiusura). Il titolo cambia a ogni giro per non trovare quella vecchia."""
    titolo_k = f"{titolo} {k}"
    file = os.path.join(cartella, f"pagina{k}.html")
    with open(file, "w", encoding="utf-8") as f:
        f.write(html.replace(f"<title>{titolo}</title>", f"<title>{titolo_k}</title>"))
    figlio = subprocess.Popen([exe, "--app=file:///" + file.replace(os.sep, "/"),
                               "--user-data-dir=" + os.path.join(cartella, f"profilo{k}"), "--no-first-run",
                               "--no-default-browser-check"])
    return figlio, trova(titolo_k)


def chiudi(figlio) -> None:
    # Il browser lancia altri processi: taskkill /T li chiude tutti (kill() solo il primo).
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(figlio.pid)], capture_output=True)


def chiavi(indice: web.Indice) -> list[tuple]:
    return [tuple(getattr(v, c) for c in CAMPI) for v in indice.voci]


def differenze(a: list[tuple], b: list[tuple]) -> str:
    if a == b:
        return ""
    if len(a) != len(b):
        return f"{len(a)} voci contro {len(b)}"
    i = next(i for i in range(len(a)) if a[i] != b[i])
    return f"prima differenza alla voce {i}: {a[i]} contro {b[i]}"


def vecchio(hwnd: int) -> dict:
    """La lettura com'era: costruisci, riprovando finché la pagina c'è (come faceva Pagina._legge)."""
    t0 = time.perf_counter()
    indice = web._con_pazienza(lambda: web.costruisci(hwnd))
    giro = (time.perf_counter() - t0) * 1000
    if indice is None or not indice.voci:
        return {"errore": "pagina non letta"}
    return {"voci": len(indice.voci), "ms": indice.ms, "attesa": giro}


def lettura_continua(hwnd: int, primo: web.Indice, tutto: web.Indice, focus: dict) -> list[str]:
    """Grillo+A con solo l'inizio della pagina: dice quello che c'è e, se nessuno l'ha interrotto,
    continua quando arriva il resto. E il testo della pagina (per il modello) non è mai mezzo."""
    problemi = []
    voce = VoceFinta()
    voce.parla = lambda: True  # la lettura è ancora in corso quando arriva tutta la pagina
    p = web.Pagina(voce, TastiFinti(), lambda d: d.get("nome", ""), RUOLI, lambda ev: None)
    p.pronto(hwnd, primo, focus)
    if p.testo(hwnd):
        problemi.append("testo della pagina dato con l'indice parziale")
    p.cursore = len(primo.voci) - 3
    p.leggi_da_qui()
    prima = len(voce.detto)
    p.pronto(hwnd, tutto, focus)
    atteso = [p._detto(tutto.voci[i]) for i in range(len(primo.voci) - 3, len(tutto.voci))
              if web._leggibile(tutto.voci, i)][:500]
    if voce.detto != atteso:
        problemi.append(f"Grillo+A con l'indice parziale: {prima} + {len(voce.detto) - prima} frasi, "
                        f"attese {len(atteso)}; prima diversa: "
                        f"{next(((a, b) for a, b in zip(voce.detto, atteso) if a != b), None)}")
    if not p.testo(hwnd):
        problemi.append("niente testo della pagina con l'indice completo")
    return problemi


def nuovo(hwnd: int, davanti: Davanti, controlla: bool) -> dict:
    """I due passi, con il thread vero di web.Pagina; con controlla, anche le prove senza tasti."""
    q: queue.Queue = queue.Queue()
    voce = VoceFinta()
    p = web.Pagina(voce, TastiFinti(), lambda d: d.get("nome", ""), RUOLI, lambda ev: q.put((time.perf_counter(), ev)))
    davanti.hwnd = hwnd
    t0 = time.perf_counter()
    p._richiedi(hwnd)
    quando, (_, _, primo) = q.get(timeout=30)
    esito = {"attesa_tasti": (quando - t0) * 1000}
    if primo is None or not primo.voci:
        return {"errore": "pagina non letta"}
    esito.update(primo_voci=len(primo.voci), primo_ms=primo.ms)
    if primo.completo:
        esito.update(voci=len(primo.voci), ms_tutto=primo.ms_tutto, attesa_tutto=esito["attesa_tasti"], passi=1)
        tutto = primo
    else:
        problemi: list[str] = []
        focus = {"rid": primo.doc_rid, "tipo": web._DOCUMENTO, "nome": ""}  # una pagina appena aperta
        if controlla:
            p.pronto(hwnd, primo, focus)
            if p.indice is not primo or not p.dentro or p.tasti.rapidi is None:
                problemi.append("indice parziale non usato")
            p.rapido(False, False, VK["h"], time.perf_counter())
            p.rapido(False, False, VK["2"], time.perf_counter())
            attesi = ["Pagina grande, titolo di livello 1", "Sezione 0, titolo di livello 2"]
            if voce.detto[-2:] != attesi:
                problemi.append(f"tasti sull'indice parziale: {voce.detto[-2:]} invece di {attesi}")
            # In fondo all'indice parziale H deve aspettare il resto, non dire «non ci sono altri titoli».
            p.cursore = len(primo.voci) - 1
            ultimo_rid = primo.voci[p.cursore].rid
            p.rapido(False, False, VK["h"], time.perf_counter())
            if voce.detto[-1:] != ["Leggo il resto della pagina"] or p._sospeso is None:
                problemi.append(f"in fondo all'indice parziale: {voce.detto[-1:]}")
        quando, (_, _, tutto) = q.get(timeout=60)
        if tutto is None:
            return {"errore": "secondo passo non riuscito"}
        esito.update(voci=len(tutto.voci), ms_tutto=tutto.ms_tutto, attesa_tutto=(quando - t0) * 1000, passi=2,
                     ms_finale=tutto.ms)
        if tutto.ms != primo.ms or not tutto.completo:
            problemi.append(f"indice finale: ms {tutto.ms:.0f} (primo {primo.ms:.0f}), completo {tutto.completo}")
        d = differenze(chiavi(primo), chiavi(tutto)[:len(primo.voci)])
        if d:
            problemi.append(f"l'inizio non è l'inizio della pagina intera: {d}")
        if controlla:
            p.pronto(hwnd, tutto, focus)
            pos = tutto.per_rid.get(ultimo_rid)
            dopo = next((i for i in range(pos + 1, len(tutto.voci)) if tutto.voci[i].livello), None)
            atteso = f"{tutto.voci[dopo].nome}, titolo di livello {tutto.voci[dopo].livello}" if dopo else "?"
            if p.indice is not tutto:
                problemi.append("indice completo non usato")
            elif p.cursore != dopo or voce.detto[-1] != atteso:
                problemi.append(f"tasto in attesa: detto {voce.detto[-1]!r}, cursore {p.cursore}; atteso {atteso!r} "
                                f"alla voce {dopo}")
            # Il cursore resta sullo stesso elemento quando l'indice si rilegge (stessa pagina).
            rid = tutto.voci[p.cursore].rid
            di_nuovo = web.costruisci(hwnd)
            p.pronto(hwnd, di_nuovo, focus)
            if p.indice.voci[p.cursore].rid != rid:
                problemi.append("cursore perso rileggendo la pagina")
            problemi += lettura_continua(hwnd, primo, tutto, focus)
        esito["problemi"] = problemi
    # Uguaglianza con una lettura unica della stessa pagina, fatta adesso.
    unica = web.costruisci(hwnd)
    esito["uguale"] = differenze(chiavi(tutto), chiavi(unica)) if unica else "lettura unica non riuscita"
    return esito


def mediana(righe: list[dict], chiave: str) -> str:
    valori = [r[chiave] for r in righe if chiave in r]
    if not valori:
        return "-"
    return f"{statistics.median(valori):5.0f} ms (min {min(valori):.0f}, max {max(valori):.0f}, n {len(valori)})"


def browser(quale: str, giri: int, cartella: str, davanti: Davanti) -> bool:
    exe = next((e for e in BROWSER[quale] if os.path.exists(e)), "")
    print(f"\n===== {quale}: {exe or 'non trovato'}", flush=True)
    if not exe:
        return True
    cartella = os.path.join(cartella, quale)
    os.mkdir(cartella)
    k, tutto_ok = 0, True
    righe_v, righe_n = [], []

    def giro(modo: str, html: str, titolo: str, controlla: bool = False) -> dict:
        nonlocal k
        k += 1
        figlio, hwnd = apri(exe, cartella, k, html, titolo)
        try:
            if not hwnd:
                return {"errore": "finestra non trovata"}
            time.sleep(0.3)
            eventi.focus_ora()  # come il lettore quando il focus arriva nella finestra: il browser si sveglia
            return vecchio(hwnd) if modo == "vecchio" else nuovo(hwnd, davanti, controlla)
        finally:
            chiudi(figlio)
            time.sleep(0.5)

    grande = pagina_grande()
    for g in range(giri):
        for modo in (("vecchio", "nuovo") if g % 2 == 0 else ("nuovo", "vecchio")):
            r = giro(modo, grande, "Grillo pagina grande", controlla=modo == "nuovo")
            if modo == "vecchio":
                righe_v.append(r)
                print(f"  giro {g} vecchio: {r}", flush=True)
            else:
                righe_n.append(r)
                print(f"  giro {g} nuovo:   " + ", ".join(
                    f"{c} {r[c]:.0f}" if isinstance(r.get(c), float) else f"{c} {r.get(c)!r}" for c in r), flush=True)
            if "errore" in r or r.get("problemi") or r.get("uguale"):
                tutto_ok = False
    r = giro("nuovo", PAGINA_WEB, "Grillo pagina di prova")
    print(f"  pagina corta: {r}", flush=True)
    if "errore" in r or r.get("passi") != 1 or r.get("uguale"):
        tutto_ok = False
    print(f"  --- {quale}, pagina grande, {giri} giri a freddo, alternati")
    print(f"  vecchio (un passo), indice.ms:         {mediana(righe_v, 'ms')}")
    print(f"  nuovo, primo passo (i tasti funzionano): {mediana(righe_n, 'primo_ms')}")
    print(f"  voci lette dal primo passo:            {mediana(righe_n, 'primo_voci').replace(' ms', '')}")
    print(f"  nuovo, tutta la pagina (somma passi):  {mediana(righe_n, 'ms_tutto')}")
    print(f"  dalla richiesta, con le attese: vecchio {mediana(righe_v, 'attesa')}")
    print(f"                                  nuovo ai tasti {mediana(righe_n, 'attesa_tasti')}")
    print(f"                                  nuovo a tutto  {mediana(righe_n, 'attesa_tutto')}")
    print(f"  uguaglianza e prove senza tasti: {'tutto bene' if tutto_ok else 'PROBLEMI (vedi sopra)'}", flush=True)
    return tutto_ok


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("quali", nargs="*", help="edge, chrome (senza: tutti e due)")
    ap.add_argument("-n", "--giri", type=int, default=5)
    a = ap.parse_args()
    quali = [q for q in a.quali if q in BROWSER] or list(BROWSER)
    acceso = ctypes.c_int()
    ctypes.windll.user32.SystemParametersInfoW(0x0046, 0, ctypes.byref(acceso), 0)
    if not acceso.value:
        print("Attenzione: Windows non sa di un lettore di schermo acceso (lo accende Grillo): i browser "
              "potrebbero esporre meno e le misure non valere per il banco.")
    davanti = Davanti(web.user32)
    web.user32 = davanti
    cartella = tempfile.mkdtemp(prefix="grillo_misura_")
    ok = True
    try:
        for q in quali:
            ok = browser(q, a.giri, cartella, davanti) and ok
    finally:
        time.sleep(1)
        shutil.rmtree(cartella, ignore_errors=True)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
