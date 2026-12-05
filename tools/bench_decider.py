# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Confronta i decisori (locale, llm, jev) su casi finti di "cosa cliccare".

    .venv\\Scripts\\python tools\\bench_decider.py locale llm jev

Ogni caso ha i controlli di una finestra e la risposta giusta. Non tocca lo schermo.
Con la regola sulle parole accesa (scelta.py) i casi che decide lei non vanno al motore: per
provare solo il motore, GRILLO_SCELTA_LOCALE=0.
"""

import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from grillo import decider  # noqa: E402
from grillo.config import CONFIG  # noqa: E402

CASES = [
    ("Chat | Microsoft Teams", "la chat con Costa", "3", [
        "campo di testo «Cerca»", "pulsante «Nuova chat»", "voce «Davide Costa, Ok ci sentiamo domani, 16:20»",
        "voce «Mario Rossi, Ti ho mandato il file, ieri»", "voce «Team Commerciale, Laura: riunione alle 10»",
        "voce «Giulia Bianchi, Grazie!, lun»", "scheda «Chat»", "scheda «Attività»", "scheda «Calendario»",
        "pulsante «Filtro»", "pulsante «Altre opzioni»", "voce «Anna Neri, Perfetto, gio»"]),
    ("Davide Costa | Microsoft Teams", "il pulsante per inviare il messaggio", "4", [
        "pulsante «Allega file»", "pulsante «Emoji»", "pulsante «Formato»", "pulsante «Invia (Ctrl+Invio)»",
        "campo di testo «Digita un messaggio»", "pulsante «Videochiamata»", "pulsante «Chiamata audio»",
        "scheda «Chat»", "scheda «File»", "pulsante «Altre opzioni»"]),
    ("Davide Costa | Microsoft Teams", "il campo dove scrivere il messaggio", "5", [
        "campo di testo «Cerca»", "pulsante «Allega file»", "pulsante «Emoji»", "pulsante «Invia (Ctrl+Invio)»",
        "campo di testo «Digita un messaggio»", "pulsante «Videochiamata»", "scheda «Chat»", "scheda «File»"]),
    ("Posta in arrivo - Outlook", "la mail di Giulia sul preventivo", "2", [
        "voce «Marco Verdi, Riunione di venerdì, 09:12»", "voce «Giulia Bianchi, Preventivo impianto Colleverde, ieri»",
        "voce «Giulia Bianchi, Auguri di buon compleanno, lun»", "voce «Negozio Esempio, Il tuo ordine è stato spedito»",
        "pulsante «Nuova mail»", "pulsante «Elimina»", "pulsante «Archivia»", "campo di testo «Cerca»",
        "voce «Laura Gialli, Re: preventivo uffici, mar»", "scheda «Home»", "scheda «Visualizza»"]),
    ("Esplora file", "la cartella dei download", "3", [
        "voce «Desktop»", "voce «Documenti»", "voce «Download»", "voce «Immagini»", "voce «Musica»",
        "pulsante «Indietro»", "pulsante «Avanti»", "campo di testo «Cerca in Home»", "pulsante «Nuovo»",
        "voce «Questo PC»", "voce «Rete»"]),
    ("Impostazioni", "la sezione per il Bluetooth", "2", [
        "voce «Sistema»", "voce «Bluetooth e dispositivi»", "voce «Rete e Internet»", "voce «Personalizzazione»",
        "voce «App»", "voce «Account»", "voce «Data/ora e lingua»", "voce «Accessibilità»",
        "voce «Privacy e sicurezza»", "voce «Windows Update»", "campo di testo «Trova un'impostazione»"]),
    ("Documento1 - Word", "salva il documento", "2", [
        "scheda «File»", "pulsante «Salva (Ctrl+S)»", "pulsante «Annulla (Ctrl+Z)»", "pulsante «Ripeti»",
        "pulsante «Condividi»", "pulsante «Commenti»", "scheda «Home»", "scheda «Inserisci»",
        "pulsante «Grassetto»", "pulsante «Corsivo»", "pulsante «Chiudi»"]),
    ("YouTube - Google Chrome", "chiudi la scheda di YouTube", "3", [
        "scheda «YouTube»", "scheda «Gmail»", "pulsante «Chiudi scheda YouTube»", "pulsante «Chiudi scheda Gmail»",
        "pulsante «Nuova scheda»", "pulsante «Indietro»", "pulsante «Ricarica»", "campo di testo «Barra degli indirizzi»",
        "pulsante «Chiudi»", "pulsante «Riduci a icona»"]),
]


def run(engine: str) -> None:
    object.__setattr__(CONFIG, "decider", engine)
    ok, times, engines = 0, [], []
    for title, target, gold, labels in CASES:
        options = {str(i + 1): label for i, label in enumerate(labels)}
        try:
            d = decider.choose(decider.STATE.format(title), decider.DOMANDA.format(target), options)
        except Exception as e:
            print(f"  {engine}: errore {e}")
            return
        ok += d.choice == gold
        times.append(d.seconds)
        engines.append(d.engine)
        mark = "ok " if d.choice == gold else "NO "
        print(f"  {mark} {target[:40]:40s} -> {options.get(d.choice, d.choice)[:42]:42s} {d.confidence:.2f} "
              f"{d.seconds:.2f}s {d.engine}")
    regola = sum(1 for e in engines if e == "regola")
    print(f"{engine}: {ok}/{len(CASES)} giuste, tempo mediano {statistics.median(times):.2f}s, max {max(times):.2f}s, "
          f"totale {sum(times):.1f}s; decise dalla regola sulle parole {regola}, dal motore {engine} "
          f"{len(engines) - regola}\n")


if __name__ == "__main__":
    for engine in sys.argv[1:] or ["locale"]:
        print(f"== {engine}")
        run(engine)
