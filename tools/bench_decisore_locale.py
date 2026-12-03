# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Banco del decisore locale (grillo/decisore_locale.py): quale reranker, con che soglia e margine.

    .venv\\Scripts\\python tools\\bench_decisore_locale.py              tutti i modelli in modelli\\decisore
    .venv\\Scripts\\python tools\\bench_decisore_locale.py --dettagli   caso per caso, con il modello scelto

Gli stessi casi di tools/bench_scelta.py: «taratura» (75 finestre come quelle del PC finto, molti
senza risposta giusta, «0», o ambigui, «?») per scegliere soglia e margine, e «ufficiali» (banco del
decisore e decisioni s-decisore della suite) per controllarli. La regola: nessun clic sbagliato; poi
più casi decisi possibile. Sui «0» e «?» qualunque scelta è un errore. Prima del reranker c'è la
regola sulle parole (scelta.py), come in decider.choose: si misura anche la catena intera.
"""

import argparse
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from bench_scelta import TARATURA, opzioni_di, ufficiali  # noqa: E402
from grillo import decisore_locale, scelta  # noqa: E402

SOGLIE = [0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5, 0.6, 0.7, 0.8]
MARGINI = [0.0, 0.05, 0.1, 0.15, 0.2, 0.3]


def punteggia(r, casi) -> list[dict]:
    out = []
    for titolo, etichette, obiettivo, giusta in casi:
        opzioni = opzioni_di(etichette)
        s = decisore_locale.scegli(obiettivo, opzioni, soglia=2.0, reranker=r)  # soglia impossibile: solo punteggi
        regola = scelta.scegli(obiettivo, opzioni, titolo)
        out.append({"obiettivo": obiettivo, "giusta": giusta, "opzioni": opzioni, "ordine": s.ordine,
                    "primo": s.punteggio, "distacco": s.distacco, "ms": s.ms, "n": len(etichette),
                    "regola": opzioni.get(regola.scelta) if regola.scelta else None})
    return out


def conta(punti: list[dict], soglia: float, margine: float, con_regola: bool) -> tuple[int, int, list[str]]:
    decisi = errori = 0
    sbagli = []
    for p in punti:
        scelto = p["regola"] if con_regola and p["regola"] else None
        if scelto is None and p["primo"] >= soglia and p["distacco"] >= margine:
            scelto = p["opzioni"][p["ordine"][0][0]]
        if scelto:
            decisi += 1
            if scelto != p["giusta"]:
                errori += 1
                sbagli.append(f"{p['obiettivo']} -> {scelto} (giusta: {p['giusta']})")
    return decisi, errori, sbagli


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--dettagli", action="store_true")
    a.add_argument("--modelli", nargs="*", default=[m for m in decisore_locale.MODELLI if decisore_locale.disponibile(m)])
    args = a.parse_args()
    insiemi = {"taratura": TARATURA, "ufficiali": ufficiali()}
    for nome in args.modelli:
        r = decisore_locale.Reranker(nome)
        punteggia(r, TARATURA[:3])  # riscaldamento
        punti = {k: punteggia(r, v) for k, v in insiemi.items()}
        print(f"\n== {nome}")
        for k, pp in punti.items():
            con = [p for p in pp if p["giusta"] not in ("0", "?")]
            primo_giusto = sum(1 for p in con if p["opzioni"][p["ordine"][0][0]] == p["giusta"])
            giusti = [p["primo"] for p in con if p["opzioni"][p["ordine"][0][0]] == p["giusta"]]
            senza = [p["primo"] for p in pp if p["giusta"] in ("0", "?")]
            ms = [p["ms"] for p in pp]
            print(f"  {k}: {len(pp)} casi, {len(con)} con una risposta; il primo è giusto in {primo_giusto}/{len(con)}. "
                  f"Punteggio del primo: giusti mediana {statistics.median(giusti):.2f} (min {min(giusti):.2f}); "
                  f"senza risposta mediana {statistics.median(senza):.2f} (max {max(senza):.2f}). "
                  f"Tempo: mediana {statistics.median(ms):.0f} ms, max {max(ms):.0f} ms "
                  f"({statistics.median(p['n'] for p in pp):.0f} candidati di mediana)")
        # Soglia e margine dalla taratura: zero errori, poi più decisi (con la regola davanti).
        migliori = []
        for soglia in SOGLIE:
            for margine in MARGINI:
                d, e, _ = conta(punti["taratura"], soglia, margine, True)
                if e == 0:
                    migliori.append((d, -soglia, -margine))
        if not migliori:
            print("  nessuna soglia senza errori sulla taratura")
            continue
        d, s, m = max(migliori)
        soglia, margine = -s, -m
        print(f"  scelta sulla taratura: soglia {soglia}, margine {margine}")
        for k, pp in punti.items():
            solo_regola = conta(pp, 9, 9, True)
            catena = conta(pp, soglia, margine, True)
            solo_modello = conta(pp, soglia, margine, False)
            print(f"  {k}: regola sola {solo_regola[0]}/{len(pp)} decisi ({solo_regola[1]} errori); "
                  f"regola + {nome} {catena[0]}/{len(pp)} ({catena[1]} errori); "
                  f"{nome} da solo {solo_modello[0]}/{len(pp)} ({solo_modello[1]} errori)")
            for s in catena[2]:
                print(f"     NO {s}")
        if args.dettagli:
            for k, pp in punti.items():
                print(f"  -- {k}")
                for p in pp:
                    primo = p["opzioni"][p["ordine"][0][0]]
                    segno = "ok" if primo == p["giusta"] else ("--" if p["giusta"] in ("0", "?") else "NO")
                    print(f"   {segno} {p['primo']:.2f} +{p['distacco']:.2f} {p['obiettivo'][:40]:40s} {primo[:40]:40s} "
                          f"(giusta: {p['giusta'][:30]})")


if __name__ == "__main__":
    main()
