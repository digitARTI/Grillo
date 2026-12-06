# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Bench of the local choice of the control (grillo/choice.py), with no network and no screen.

    .venv\\Scripts\\python tools\\bench_choice.py            cases, timings, errors
    .venv\\Scripts\\python tools\\bench_choice.py --dettagli case by case
    .venv\\Scripts\\python tools\\bench_choice.py --griglia  order of the candidates with and without e5

Two sets:
- "official" («ufficiali»): the cases of tools/bench_decider.py and the «s-decisore» decisions of the model suite,
  written before the local choice (they serve as a test, not for tuning);
- "tuning" («taratura»): windows like those of the fake PC, with goals as the brain writes them (in words,
  or with a name between «» that is not exactly the control's own), many with no right answer among the
  candidates («0») or ambiguous («?»).
For each set: how many cases the local choice decides by itself (the rest goes to the network decider) and
how many of these it gets wrong. On «0» and «?» any local choice is an error: the model must decide.
"""

import argparse
import os
import re
import statistics
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from grillo import route, choice  # noqa: E402

CHROME = ["pulsante «Riduci a icona»", "pulsante «Ingrandisci»", "pulsante «Chiudi»"]
OUTLOOK = CHROME + [
    "pulsante «Nuova mail»", "campo di testo «Cerca»", "pulsante «Chatta con Copilot»", "pulsante «Impostazioni»",
    "pulsante «Posta»", "pulsante «Calendario»", "pulsante «Copilot»", "pulsante «Persone»", "voce «Posta in arrivo»",
    "voce «Posta inviata»", "voce «Bozze»", "voce «Posta eliminata»", "voce «Archivio»",
    "voce «Non letto, Giulia Bianchi, Preventivo impianto Colleverde, 09:12»", "voce «Marco Verdi, Riunione di venerdì, ieri»",
    "voce «Forniture Esempio, Listino prezzi 2026, lun»", "voce «Giulia Bianchi, Auguri di buon compleanno, mar»",
    "pulsante «Rispondi»", "pulsante «Rispondi a tutti»", "pulsante «Inoltra»", "pulsante «Elimina»",
    "pulsante «Archivia»"]
TEAMS = CHROME + [
    "scheda «Attività»", "scheda «Chat»", "scheda «Team»", "scheda «Calendario»", "scheda «Chiamate»",
    "campo di testo «Cerca»", "pulsante «Nuova chat»", "voce «Mario Rossi, Ci sei domani?, 10:02»",
    "voce «Giulia Bianchi, Ti ho girato il preventivo, ieri»", "voce «Team Commerciale, Laura: riunione alle 10, lun»",
    "voce «Commerciale > Generale»", "campo di testo «Digita un messaggio»", "pulsante «Invia (Ctrl+Invio)»",
    "pulsante «Allega file»", "pulsante «Emoji»", "pulsante «Videochiamata»", "pulsante «Chiamata audio»"]
WORD = CHROME + [
    "scheda «File»", "scheda «Home»", "scheda «Inserisci»", "scheda «Layout»", "scheda «Revisione»",
    "scheda «Visualizza»", "pulsante «Salva (Ctrl+S)»", "pulsante «Annulla (Ctrl+Z)»", "pulsante «Ripeti (Ctrl+Y)»",
    "pulsante «Grassetto (Ctrl+G)»", "pulsante «Corsivo (Ctrl+I)»", "pulsante «Sottolineato (Ctrl+S)»",
    "menu a tendina «Carattere»", "menu a tendina «Dimensione carattere»", "pulsante «Condividi»",
    "pulsante «Commenti»", "campo di testo «Corpo del documento»"]
EXPLORER = CHROME + [
    "pulsante «Indietro»", "pulsante «Avanti»", "pulsante «Su»", "campo di testo «Barra degli indirizzi»",
    "campo di testo «Cerca in Documenti»", "pulsante «Nuovo»", "pulsante «Taglia»", "pulsante «Copia»",
    "pulsante «Incolla»", "pulsante «Rinomina»", "pulsante «Elimina»", "voce «Desktop»", "voce «Download»",
    "voce «Documenti»", "voce «Immagini»", "voce «Questo PC»", "voce «Preventivo Colleverde.docx»",
    "voce «Ore marzo.xlsx»", "voce «Listino 2026.pdf»"]
SETTINGS = CHROME + [
    "voce «Sistema»", "voce «Bluetooth e dispositivi»", "voce «Rete e Internet»", "voce «Personalizzazione»",
    "voce «App»", "voce «Account»", "voce «Data/ora e lingua»", "voce «Giochi»", "voce «Accessibilità»",
    "voce «Privacy e sicurezza»", "voce «Windows Update»", "campo di testo «Trova un'impostazione»"]
EDGE = CHROME + [
    "pulsante «Indietro»", "pulsante «Avanti»", "pulsante «Aggiorna»", "campo di testo «Barra degli indirizzi e di ricerca»",
    "pulsante «Aggiungi questa pagina ai preferiti (Ctrl+D)»", "scheda «Meteo Bologna - Meteo Esempio»",
    "scheda «Posta in arrivo - Outlook»", "pulsante «Chiudi scheda»", "pulsante «Nuova scheda»",
    "pulsante «Impostazioni e altro (Alt+F)»", "link «Previsioni 15 giorni»", "link «Radar»"]
MANAGEMENT_APP = ["scritta «Home»", "scritta «Ticket»", "scritta «Ore»", "scritta «Report»", "scritta «Esci»",
         "scritta «Nuova registrazione»", "scritta «Salva»", "scritta «Annulla»", "scritta «N. ticket»",
         "scritta «Data»", "scritta «Ore lavorate»", "scritta «Descrizione»"]
CALCULATOR = CHROME + [f"pulsante «{n}»" for n in (
    "Zero", "Uno", "Due", "Tre", "Quattro", "Cinque", "Sei", "Sette", "Otto", "Nove", "Più", "Meno",
    "Moltiplica per", "Dividi per", "Uguale a", "Cancella", "Cancella voce", "Virgola decimale", "Percentuale")]

# (window, controls, goal, answer): the answer is the right label, «0» if there is none, «?» if ambiguous.
CALIBRATION = [
    ("Posta in arrivo - Outlook", OUTLOOK, "il pulsante per rispondere solo al mittente", "pulsante «Rispondi»"),
    ("Posta in arrivo - Outlook", OUTLOOK, "pulsante «Rispondi a tutti»", "pulsante «Rispondi a tutti»"),
    ("Posta in arrivo - Outlook", OUTLOOK, "la cartella della posta inviata", "voce «Posta inviata»"),
    ("Posta in arrivo - Outlook", OUTLOOK, "le bozze", "voce «Bozze»"),
    ("Posta in arrivo - Outlook", OUTLOOK, "la mail di Marco sulla riunione", "voce «Marco Verdi, Riunione di venerdì, ieri»"),
    ("Posta in arrivo - Outlook", OUTLOOK, "la mail del listino", "voce «Forniture Esempio, Listino prezzi 2026, lun»"),
    ("Posta in arrivo - Outlook", OUTLOOK, "inoltrare la mail", "pulsante «Inoltra»"),
    ("Posta in arrivo - Outlook", OUTLOOK, "aprire il calendario", "pulsante «Calendario»"),
    ("Posta in arrivo - Outlook", OUTLOOK, "scrivere una nuova mail", "pulsante «Nuova mail»"),
    ("Posta in arrivo - Outlook", OUTLOOK, "le impostazioni di Outlook", "pulsante «Impostazioni»"),
    ("Posta in arrivo - Outlook", OUTLOOK, "voce «Giulia Bianchi, Preventivo impianto Colleverde»",
     "voce «Non letto, Giulia Bianchi, Preventivo impianto Colleverde, 09:12»"),
    ("Posta in arrivo - Outlook", OUTLOOK, "voce «Giulia Bianchi»", "?"),
    ("Posta in arrivo - Outlook", OUTLOOK, "apri la mail", "?"),
    ("Posta in arrivo - Outlook", OUTLOOK, "il pulsante per stampare la mail", "0"),
    ("Posta in arrivo - Outlook", OUTLOOK, "la mail di Paolo Neri", "0"),
    ("Posta in arrivo - Outlook", OUTLOOK, "allegare un file", "0"),
    ("Posta in arrivo - Outlook", OUTLOOK, "segnare la mail come letta", "0"),
    ("Chat | Microsoft Teams", TEAMS, "la chat con Mario", "voce «Mario Rossi, Ci sei domani?, 10:02»"),
    ("Chat | Microsoft Teams", TEAMS, "il canale Generale del team Commerciale", "voce «Commerciale > Generale»"),
    ("Chat | Microsoft Teams", TEAMS, "la scheda dei team", "scheda «Team»"),
    ("Chat | Microsoft Teams", TEAMS, "avviare una videochiamata", "pulsante «Videochiamata»"),
    ("Chat | Microsoft Teams", TEAMS, "pulsante «Invia»", "pulsante «Invia (Ctrl+Invio)»"),
    ("Chat | Microsoft Teams", TEAMS, "allegare un file al messaggio", "pulsante «Allega file»"),
    ("Chat | Microsoft Teams", TEAMS, "la casella per scrivere il messaggio", "campo di testo «Digita un messaggio»"),
    ("Chat | Microsoft Teams", TEAMS, "il calendario di Teams", "scheda «Calendario»"),
    ("Chat | Microsoft Teams", TEAMS, "la chat con Paolo Neri", "0"),
    ("Chat | Microsoft Teams", TEAMS, "condividere lo schermo", "0"),
    ("Chat | Microsoft Teams", TEAMS, "il pulsante per alzare la mano", "0"),
    ("Chat | Microsoft Teams", TEAMS, "voce «Commerciale»", "?"),
    ("Documento1 - Word", WORD, "pulsante «Salva»", "pulsante «Salva (Ctrl+S)»"),
    ("Documento1 - Word", WORD, "mettere il testo in grassetto", "pulsante «Grassetto (Ctrl+G)»"),
    ("Documento1 - Word", WORD, "annullare l'ultima modifica", "pulsante «Annulla (Ctrl+Z)»"),
    ("Documento1 - Word", WORD, "la scheda per inserire", "scheda «Inserisci»"),
    ("Documento1 - Word", WORD, "il menu per scegliere il tipo di carattere", "menu a tendina «Carattere»"),
    ("Documento1 - Word", WORD, "il corpo del documento", "campo di testo «Corpo del documento»"),
    ("Documento1 - Word", WORD, "la dimensione del carattere", "menu a tendina «Dimensione carattere»"),
    ("Documento1 - Word", WORD, "il pulsante Esporta in PDF", "0"),
    ("Documento1 - Word", WORD, "aprire Excel", "0"),
    ("Documento1 - Word", WORD, "il pulsante per inviare", "0"),
    ("Documenti - Esplora file", EXPLORER, "il file delle ore di marzo", "voce «Ore marzo.xlsx»"),
    ("Documenti - Esplora file", EXPLORER, "il preventivo per Colleverde", "voce «Preventivo Colleverde.docx»"),
    ("Documenti - Esplora file", EXPLORER, "la cartella Immagini", "voce «Immagini»"),
    ("Documenti - Esplora file", EXPLORER, "tornare alla cartella precedente", "pulsante «Indietro»"),
    ("Documenti - Esplora file", EXPLORER, "rinominare il file", "pulsante «Rinomina»"),
    ("Documenti - Esplora file", EXPLORER, "il listino in pdf", "voce «Listino 2026.pdf»"),
    ("Documenti - Esplora file", EXPLORER, "la cartella Video", "0"),
    ("Documenti - Esplora file", EXPLORER, "il file del contratto", "0"),
    ("Impostazioni", SETTINGS, "gli aggiornamenti di Windows", "voce «Windows Update»"),
    ("Impostazioni", SETTINGS, "le impostazioni del wifi", "voce «Rete e Internet»"),
    ("Impostazioni", SETTINGS, "cambiare lo sfondo del desktop", "voce «Personalizzazione»"),
    ("Impostazioni", SETTINGS, "la lingua del sistema", "voce «Data/ora e lingua»"),
    ("Impostazioni", SETTINGS, "il campo per cercare un'impostazione", "campo di testo «Trova un'impostazione»"),
    ("Impostazioni", SETTINGS, "il pannello di controllo", "0"),
    ("Impostazioni", SETTINGS, "la stampante", "0"),
    ("Meteo Bologna - Microsoft Edge", EDGE, "la barra degli indirizzi", "campo di testo «Barra degli indirizzi e di ricerca»"),
    ("Meteo Bologna - Microsoft Edge", EDGE, "ricaricare la pagina", "pulsante «Aggiorna»"),
    ("Meteo Bologna - Microsoft Edge", EDGE, "la scheda di Outlook", "scheda «Posta in arrivo - Outlook»"),
    ("Meteo Bologna - Microsoft Edge", EDGE, "aggiungere la pagina ai preferiti",
     "pulsante «Aggiungi questa pagina ai preferiti (Ctrl+D)»"),
    ("Meteo Bologna - Microsoft Edge", EDGE, "le previsioni dei prossimi giorni", "link «Previsioni 15 giorni»"),
    ("Meteo Bologna - Microsoft Edge", EDGE, "aprire una nuova scheda", "pulsante «Nuova scheda»"),
    ("Meteo Bologna - Microsoft Edge", EDGE, "scaricare il file", "0"),
    ("Meteo Bologna - Microsoft Edge", EDGE, "la scheda di YouTube", "0"),
    ("GESTIONALE", MANAGEMENT_APP, "il pulsante per registrare nuove ore", "scritta «Nuova registrazione»"),
    ("GESTIONALE", MANAGEMENT_APP, "salvare la registrazione", "scritta «Salva»"),
    ("GESTIONALE", MANAGEMENT_APP, "il campo del numero di ticket", "scritta «N. ticket»"),
    ("GESTIONALE", MANAGEMENT_APP, "l'elenco dei ticket", "scritta «Ticket»"),
    ("GESTIONALE", MANAGEMENT_APP, "esportare in Excel", "0"),
    ("GESTIONALE", MANAGEMENT_APP, "il cliente del ticket", "0"),
    ("Calcolatrice", CALCULATOR, "il tasto per moltiplicare", "pulsante «Moltiplica per»"),
    ("Calcolatrice", CALCULATOR, "il segno uguale", "pulsante «Uguale a»"),
    ("Calcolatrice", CALCULATOR, "il tasto 7", "pulsante «Sette»"),
    ("Calcolatrice", CALCULATOR, "la radice quadrata", "0"),
]


def official() -> list[tuple[str, list[str], str, str]]:
    from bench_decider import CASES
    from llm_bench.decisions import _DECISIONS

    out = []
    for title, goal, correct, labels in [*CASES, *_DECISIONS]:
        out.append((title, labels, goal, labels[int(correct) - 1] if correct != "0" else "0"))
    return out


def options_of(labels: list[str]) -> dict[str, str]:
    """Like screen._resolve: control numbers and «nessuno di questi» ("none of these")."""
    o = {str(i + 1): e for i, e in enumerate(labels)}
    o["0"] = "nessuno di questi"
    return o


def trial(cases, details: bool = False) -> dict:
    decided = errors = 0
    times, mistakes = [], []
    for title, labels, goal, correct in cases:
        options = options_of(labels)
        s = choice.choose(goal, options, title)
        times.append(s.ms)
        chosen = options.get(s.choice) if s.choice else None
        if chosen:
            decided += 1
            if chosen != correct:
                errors += 1
                mistakes.append(f"{goal} -> {chosen} (giusta: {correct})")
        if details:
            mark_one = "--" if not chosen else ("ok" if chosen == correct else "NO")
            print(f"  {mark_one} {goal[:44]:44s} {(chosen or '')[:44]:44s} {s.reason[:60]}")
    return {"casi": len(cases), "decisi": decided, "errori": errors, "tempi": times, "sbagli": mistakes}


def grid(sets) -> None:
    """Why the meaning model is not used: where the right answer sits in the order of the
    candidates, sorted in different ways (it would matter if the decider were given only the first k), and
    how far the first is ahead of the second."""
    import math

    import numpy as np

    from grillo import screen

    t0 = time.perf_counter()
    embedder = route.Embedding()  # «query: » on both sides, as in route.py
    print(f"Modello caricato in {time.perf_counter() - t0:.1f} s")

    def by_words(goal, labels):
        """Words in common weighted by rarity among the candidates: «Costa», which has only one, counts more than «chat»."""
        ha = [choice.in_common(goal, e) for e in labels]
        weight = {w: math.log(1 + len(ha) / sum(w in h for h in ha)) for h in ha for w in h}
        total = sum(weight.values()) or 1.0
        return np.array([sum(weight[w] for w in h) / total for h in ha])

    def by_similarity(goal, labels):  # the one from screen._resolve
        names = [re.sub(r"^.*?«(.*)»$", r"\1", e) for e in labels]
        return np.array([screen._similarity(goal, screen.Control(0, "", n, (0, 0, 0, 0), None)) for n in names])

    def meaning(goal, labels):
        return embedder([re.sub(r"[«»]", " ", e) for e in labels]) @ embedder([goal])[0]

    orderings = {"screen._similarity (prima)": by_similarity, "parole pesate per rarità": by_words}
    for weight in (0.0, 0.25, 0.5, 1.0):
        orderings[f"e5 + {weight} × parole"] = (lambda p: lambda o, e: meaning(o, e) + p * by_words(o, e))(weight)
    for ordering_name, score in orderings.items():
        lines = []
        for name, cases in sets.items():
            places, gaps = [], []
            for title, labels, goal, correct in cases:
                if correct in ("0", "?"):
                    continue
                p = score(goal, labels)
                order = list(np.argsort(-p, kind="stable"))
                places.append(order.index(labels.index(correct)) + 1)
                gaps.append(float(p[order[0]] - p[order[1]]))
            lines.append(f"{name} {sum(x <= 1 for x in places)}/{sum(x <= 3 for x in places)}/"
                         f"{sum(x <= 5 for x in places)} su {len(places)} (peggiore {max(places)}, "
                         f"stacco mediano {statistics.median(gaps):.3f})")
        print(f"{ordering_name:28s} prime 1/3/5: " + "; ".join(lines))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dettagli", action="store_true", dest='details')
    ap.add_argument("--griglia", action="store_true", dest='grid')
    a = ap.parse_args()
    sets = {"ufficiali": official(), "taratura": CALIBRATION}
    if a.grid:  # only here is the model needed: the choice does not use it
        grid(sets)
        return
    for name, cases in sets.items():
        print(f"== {name}")
        choice._words.cache_clear()
        choice.same_word.cache_clear()  # first round with the new labels, the second already seen
        r = trial(cases, a.details)
        warm = trial(cases)["tempi"]
        without = sum(1 for c in cases if c[3] in ("0", "?"))
        print(f"{name}: {r['decisi']}/{r['casi']} decisi in locale, {r['errori']} sbagliati "
              f"({without} casi senza risposta giusta o ambigui). Tempo: mediana {statistics.median(r['tempi']):.1f} ms "
              f"(max {max(r['tempi']):.1f}) con le etichette nuove, {statistics.median(warm):.1f} ms già viste")
        for s in r["sbagli"]:
            print(f"  SBAGLIATO: {s}")


if __name__ == "__main__":
    main()
