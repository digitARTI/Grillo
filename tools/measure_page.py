# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Quanto ci mette il lettore a leggere una pagina grande, senza tasti: la lettura in un passo
(web.costruisci, com'era) contro quella in due passi di web.Pagina, in Edge e in Chrome.

    .venv\\Scripts\\python tools\\measure_page.py                tutti e due i browser, 5 giri
    .venv\\Scripts\\python tools\\measure_page.py chrome -n 8    uno solo, 8 giri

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

from grillo import events  # noqa: E402  (prima di tutto: imposta COM multithread)
from grillo import web  # noqa: E402
from grillo.keys import VK  # noqa: E402

from bench_reader_app import BROWSER, WEB_PAGE, big_page, locate  # noqa: E402

ROLES = {50005: "collegamento", 50000: "pulsante", 50004: "campo di testo", 50002: "casella di controllo",
         50003: "casella combinata", 50006: "immagine", 50036: "tabella"}
FIELDS = ("rid", "name", "kind", "level", "ref", "aria", "tab")


class FakeVoice:
    def __init__(self):
        self.spoken: list[str] = []

    def say(self, text: str, interrupt: bool = True, since: float | None = None, written: bool = False) -> None:
        self.spoken.append(text)

    def speak(self) -> bool:
        return False


class FakeKeys:
    quick_ones = None


class Foreground:
    """Al posto di web.user32: la finestra di prova è «in primo piano» anche se Windows non gliel'ha
    data (portarcela vorrebbe un tasto finto). Il resto va al vero user32."""

    def __init__(self, real_one):
        self.real_one, self.hwnd = real_one, 0

    def GetForegroundWindow(self):
        return self.hwnd

    def __getattr__(self, name):
        return getattr(self.real_one, name)


def open_(exe: str, folder: str, k: int, html: str, title: str):
    """Una finestra nuova con un profilo nuovo (lo stesso profilo passerebbe la pagina al processo
    di prima, magari ancora in chiusura). Il titolo cambia a ogni giro per non trovare quella vecchia."""
    title_k = f"{title} {k}"
    file = os.path.join(folder, f"pagina{k}.html")
    with open(file, "w", encoding="utf-8") as f:
        f.write(html.replace(f"<title>{title}</title>", f"<title>{title_k}</title>"))
    child = subprocess.Popen([exe, "--app=file:///" + file.replace(os.sep, "/"),
                               "--user-data-dir=" + os.path.join(folder, f"profilo{k}"), "--no-first-run",
                               "--no-default-browser-check"])
    return child, locate(title_k)


def close(child) -> None:
    # Il browser lancia altri processi: taskkill /T li chiude tutti (kill() solo il primo).
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(child.pid)], capture_output=True)


def keys(index: web.Index) -> list[tuple]:
    return [tuple(getattr(v, c) for c in FIELDS) for v in index.voices]


def differences(a: list[tuple], b: list[tuple]) -> str:
    if a == b:
        return ""
    if len(a) != len(b):
        return f"{len(a)} voci contro {len(b)}"
    i = next(i for i in range(len(a)) if a[i] != b[i])
    return f"prima differenza alla voce {i}: {a[i]} contro {b[i]}"


def old_value(hwnd: int) -> dict:
    """La lettura com'era: costruisci, riprovando finché la pagina c'è (come faceva Pagina._legge)."""
    t0 = time.perf_counter()
    index = web._with_patience(lambda: web.build(hwnd))
    turn = (time.perf_counter() - t0) * 1000
    if index is None or not index.voices:
        return {"errore": "pagina non letta"}
    return {"voci": len(index.voices), "ms": index.ms, "attesa": turn}


def continuous_reading(hwnd: int, first: web.Index, everything: web.Index, focus: dict) -> list[str]:
    """Grillo+A con solo l'inizio della pagina: dice quello che c'è e, se nessuno l'ha interrotto,
    continua quando arriva il resto. E il testo della pagina (per il modello) non è mai mezzo."""
    problems = []
    voice = FakeVoice()
    voice.speak = lambda: True  # la lettura è ancora in corso quando arriva tutta la pagina
    p = web.Page(voice, FakeKeys(), lambda d: d.get("nome", ""), ROLES, lambda ev: None)
    p.ready_flag(hwnd, first, focus)
    if p.text(hwnd):
        problems.append("testo della pagina dato con l'indice parziale")
    p.cursor = len(first.voices) - 3
    p.read_from_here()
    before = len(voice.spoken)
    p.ready_flag(hwnd, everything, focus)
    expected = [p._spoken(everything.voices[i]) for i in range(len(first.voices) - 3, len(everything.voices))
              if web._readable(everything.voices, i)][:500]
    if voice.spoken != expected:
        problems.append(f"Grillo+A con l'indice parziale: {before} + {len(voice.spoken) - before} frasi, "
                        f"attese {len(expected)}; prima diversa: "
                        f"{next(((a, b) for a, b in zip(voice.spoken, expected) if a != b), None)}")
    if not p.text(hwnd):
        problems.append("niente testo della pagina con l'indice completo")
    return problems


def new(hwnd: int, in_front: Foreground, check: bool) -> dict:
    """I due passi, con il thread vero di web.Pagina; con controlla, anche le prove senza tasti."""
    q: queue.Queue = queue.Queue()
    voice = FakeVoice()
    p = web.Page(voice, FakeKeys(), lambda d: d.get("nome", ""), ROLES, lambda ev: q.put((time.perf_counter(), ev)))
    in_front.hwnd = hwnd
    t0 = time.perf_counter()
    p._request(hwnd)
    when, (_, _, first) = q.get(timeout=30)
    outcome = {"attesa_tasti": (when - t0) * 1000}
    if first is None or not first.voices:
        return {"errore": "pagina non letta"}
    outcome.update(primo_voci=len(first.voices), primo_ms=first.ms)
    if first.complete:
        outcome.update(voices=len(first.voices), ms_total=first.ms_total, attesa_tutto=outcome["attesa_tasti"], steps=1)
        everything = first
    else:
        problems: list[str] = []
        focus = {"rid": first.doc_rid, "tipo": web._DOCUMENT, "nome": ""}  # una pagina appena aperta
        if check:
            p.ready_flag(hwnd, first, focus)
            if p.index is not first or not p.inside or p.keys.quick_ones is None:
                problems.append("indice parziale non usato")
            p.quick(False, False, VK["h"], time.perf_counter())
            p.quick(False, False, VK["2"], time.perf_counter())
            expected = ["Pagina grande, titolo di livello 1", "Sezione 0, titolo di livello 2"]
            if voice.spoken[-2:] != expected:
                problems.append(f"tasti sull'indice parziale: {voice.spoken[-2:]} invece di {expected}")
            # In fondo all'indice parziale H deve aspettare il resto, non dire «non ci sono altri titoli».
            p.cursor = len(first.voices) - 1
            last_rid = first.voices[p.cursor].rid
            p.quick(False, False, VK["h"], time.perf_counter())
            if voice.spoken[-1:] != ["Leggo il resto della pagina"] or p._suspended is None:
                problems.append(f"in fondo all'indice parziale: {voice.spoken[-1:]}")
        when, (_, _, everything) = q.get(timeout=60)
        if everything is None:
            return {"errore": "secondo passo non riuscito"}
        outcome.update(voices=len(everything.voices), ms_total=everything.ms_total, attesa_tutto=(when - t0) * 1000, steps=2,
                     ms_finale=everything.ms)
        if everything.ms != first.ms or not everything.complete:
            problems.append(f"indice finale: ms {everything.ms:.0f} (primo {first.ms:.0f}), completo {everything.complete}")
        d = differences(keys(first), keys(everything)[:len(first.voices)])
        if d:
            problems.append(f"l'inizio non è l'inizio della pagina intera: {d}")
        if check:
            p.ready_flag(hwnd, everything, focus)
            pos = everything.by_rid.get(last_rid)
            after = next((i for i in range(pos + 1, len(everything.voices)) if everything.voices[i].level), None)
            want = f"{everything.voices[after].name}, titolo di livello {everything.voices[after].level}" if after else "?"
            if p.index is not everything:
                problems.append("indice completo non usato")
            elif p.cursor != after or voice.spoken[-1] != want:
                problems.append(f"tasto in attesa: detto {voice.spoken[-1]!r}, cursore {p.cursor}; atteso {want!r} "
                                f"alla voce {after}")
            # Il cursore resta sullo stesso elemento quando l'indice si rilegge (stessa pagina).
            rid = everything.voices[p.cursor].rid
            again = web.build(hwnd)
            p.ready_flag(hwnd, again, focus)
            if p.index.voices[p.cursor].rid != rid:
                problems.append("cursore perso rileggendo la pagina")
            problems += continuous_reading(hwnd, first, everything, focus)
        outcome["problemi"] = problems
    # Uguaglianza con una lettura unica della stessa pagina, fatta adesso.
    single = web.build(hwnd)
    outcome["uguale"] = differences(keys(everything), keys(single)) if single else "lettura unica non riuscita"
    return outcome


def median(lines: list[dict], key: str) -> str:
    values = [r[key] for r in lines if key in r]
    if not values:
        return "-"
    return f"{statistics.median(values):5.0f} ms (min {min(values):.0f}, max {max(values):.0f}, n {len(values)})"


def browser(which_one: str, rounds: int, folder: str, in_front: Foreground) -> bool:
    exe = next((e for e in BROWSER[which_one] if os.path.exists(e)), "")
    print(f"\n===== {which_one}: {exe or 'non trovato'}", flush=True)
    if not exe:
        return True
    folder = os.path.join(folder, which_one)
    os.mkdir(folder)
    k, all_ok = 0, True
    lines_v, lines_n = [], []

    def turn(mode: str, html: str, title: str, check: bool = False) -> dict:
        nonlocal k
        k += 1
        child, hwnd = open_(exe, folder, k, html, title)
        try:
            if not hwnd:
                return {"errore": "finestra non trovata"}
            time.sleep(0.3)
            events.focus_now()  # come il lettore quando il focus arriva nella finestra: il browser si sveglia
            return old_value(hwnd) if mode == "vecchio" else new(hwnd, in_front, check)
        finally:
            close(child)
            time.sleep(0.5)

    big = big_page()
    for g in range(rounds):
        for mode in (("vecchio", "nuovo") if g % 2 == 0 else ("nuovo", "vecchio")):
            r = turn(mode, big, "Grillo pagina grande", check=mode == "nuovo")
            if mode == "vecchio":
                lines_v.append(r)
                print(f"  giro {g} vecchio: {r}", flush=True)
            else:
                lines_n.append(r)
                print(f"  giro {g} nuovo:   " + ", ".join(
                    f"{c} {r[c]:.0f}" if isinstance(r.get(c), float) else f"{c} {r.get(c)!r}" for c in r), flush=True)
            if "errore" in r or r.get("problemi") or r.get("uguale"):
                all_ok = False
    r = turn("nuovo", WEB_PAGE, "Grillo pagina di prova")
    print(f"  pagina corta: {r}", flush=True)
    if "errore" in r or r.get("passi") != 1 or r.get("uguale"):
        all_ok = False
    print(f"  --- {which_one}, pagina grande, {rounds} giri a freddo, alternati")
    print(f"  vecchio (un passo), indice.ms:         {median(lines_v, 'ms')}")
    print(f"  nuovo, primo passo (i tasti funzionano): {median(lines_n, 'primo_ms')}")
    print(f"  voci lette dal primo passo:            {median(lines_n, 'primo_voci').replace(' ms', '')}")
    print(f"  nuovo, tutta la pagina (somma passi):  {median(lines_n, 'ms_tutto')}")
    print(f"  dalla richiesta, con le attese: vecchio {median(lines_v, 'attesa')}")
    print(f"                                  nuovo ai tasti {median(lines_n, 'attesa_tasti')}")
    print(f"                                  nuovo a tutto  {median(lines_n, 'attesa_tutto')}")
    print(f"  uguaglianza e prove senza tasti: {'tutto bene' if all_ok else 'PROBLEMI (vedi sopra)'}", flush=True)
    return all_ok


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("which", nargs="*", help="edge, chrome (senza: tutti e due)")
    ap.add_argument("-n", "--giri", type=int, default=5, dest='rounds')
    a = ap.parse_args()
    which = [q for q in a.which if q in BROWSER] or list(BROWSER)
    on = ctypes.c_int()
    ctypes.windll.user32.SystemParametersInfoW(0x0046, 0, ctypes.byref(on), 0)
    if not on.value:
        print("Attenzione: Windows non sa di un lettore di schermo acceso (lo accende Grillo): i browser "
              "potrebbero esporre meno e le misure non valere per il banco.")
    in_front = Foreground(web.user32)
    web.user32 = in_front
    folder = tempfile.mkdtemp(prefix="grillo_misura_")
    ok = True
    try:
        for q in which:
            ok = browser(q, a.rounds, folder, in_front) and ok
    finally:
        time.sleep(1)
        shutil.rmtree(folder, ignore_errors=True)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
