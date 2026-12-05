# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Banco della scelta locale del controllo (grillo/scelta.py), senza rete e senza schermo.

    .venv\\Scripts\\python tools\\bench_scelta.py            casi, tempi, errori
    .venv\\Scripts\\python tools\\bench_scelta.py --dettagli casi uno per uno
    .venv\\Scripts\\python tools\\bench_scelta.py --griglia  ordine dei candidati con e senza e5

Due insiemi:
- «ufficiali»: i casi di tools/bench_decider.py e le decisioni «s-decisore» della suite del modello,
  scritti prima della scelta locale (servono da prova, non per tarare);
- «taratura»: finestre come quelle del PC finto, con obiettivi come li scrive il cervello (a parole,
  o con un nome tra «» che non è proprio quello del controllo), molti senza risposta giusta tra i
  candidati («0») o ambigui («?»).
Per ogni insieme: quanti casi la scelta locale decide da sola (il resto va al decisore in rete) e
quanti di questi sbaglia. Su «0» e «?» qualunque scelta locale è un errore: deve decidere il modello.
"""

import argparse
import os
import re
import statistics
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from grillo import instrada, scelta  # noqa: E402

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
ESPLORA = CHROME + [
    "pulsante «Indietro»", "pulsante «Avanti»", "pulsante «Su»", "campo di testo «Barra degli indirizzi»",
    "campo di testo «Cerca in Documenti»", "pulsante «Nuovo»", "pulsante «Taglia»", "pulsante «Copia»",
    "pulsante «Incolla»", "pulsante «Rinomina»", "pulsante «Elimina»", "voce «Desktop»", "voce «Download»",
    "voce «Documenti»", "voce «Immagini»", "voce «Questo PC»", "voce «Preventivo Colleverde.docx»",
    "voce «Ore marzo.xlsx»", "voce «Listino 2026.pdf»"]
IMPOSTAZIONI = CHROME + [
    "voce «Sistema»", "voce «Bluetooth e dispositivi»", "voce «Rete e Internet»", "voce «Personalizzazione»",
    "voce «App»", "voce «Account»", "voce «Data/ora e lingua»", "voce «Giochi»", "voce «Accessibilità»",
    "voce «Privacy e sicurezza»", "voce «Windows Update»", "campo di testo «Trova un'impostazione»"]
EDGE = CHROME + [
    "pulsante «Indietro»", "pulsante «Avanti»", "pulsante «Aggiorna»", "campo di testo «Barra degli indirizzi e di ricerca»",
    "pulsante «Aggiungi questa pagina ai preferiti (Ctrl+D)»", "scheda «Meteo Bologna - Meteo Esempio»",
    "scheda «Posta in arrivo - Outlook»", "pulsante «Chiudi scheda»", "pulsante «Nuova scheda»",
    "pulsante «Impostazioni e altro (Alt+F)»", "link «Previsioni 15 giorni»", "link «Radar»"]
GESTIONALE = ["scritta «Home»", "scritta «Ticket»", "scritta «Ore»", "scritta «Report»", "scritta «Esci»",
         "scritta «Nuova registrazione»", "scritta «Salva»", "scritta «Annulla»", "scritta «N. ticket»",
         "scritta «Data»", "scritta «Ore lavorate»", "scritta «Descrizione»"]
CALCOLATRICE = CHROME + [f"pulsante «{n}»" for n in (
    "Zero", "Uno", "Due", "Tre", "Quattro", "Cinque", "Sei", "Sette", "Otto", "Nove", "Più", "Meno",
    "Moltiplica per", "Dividi per", "Uguale a", "Cancella", "Cancella voce", "Virgola decimale", "Percentuale")]

# (finestra, controlli, obiettivo, risposta): la risposta è l'etichetta giusta, «0» se non c'è, «?» se ambiguo.
TARATURA = [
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
    ("Documenti - Esplora file", ESPLORA, "il file delle ore di marzo", "voce «Ore marzo.xlsx»"),
    ("Documenti - Esplora file", ESPLORA, "il preventivo per Colleverde", "voce «Preventivo Colleverde.docx»"),
    ("Documenti - Esplora file", ESPLORA, "la cartella Immagini", "voce «Immagini»"),
    ("Documenti - Esplora file", ESPLORA, "tornare alla cartella precedente", "pulsante «Indietro»"),
    ("Documenti - Esplora file", ESPLORA, "rinominare il file", "pulsante «Rinomina»"),
    ("Documenti - Esplora file", ESPLORA, "il listino in pdf", "voce «Listino 2026.pdf»"),
    ("Documenti - Esplora file", ESPLORA, "la cartella Video", "0"),
    ("Documenti - Esplora file", ESPLORA, "il file del contratto", "0"),
    ("Impostazioni", IMPOSTAZIONI, "gli aggiornamenti di Windows", "voce «Windows Update»"),
    ("Impostazioni", IMPOSTAZIONI, "le impostazioni del wifi", "voce «Rete e Internet»"),
    ("Impostazioni", IMPOSTAZIONI, "cambiare lo sfondo del desktop", "voce «Personalizzazione»"),
    ("Impostazioni", IMPOSTAZIONI, "la lingua del sistema", "voce «Data/ora e lingua»"),
    ("Impostazioni", IMPOSTAZIONI, "il campo per cercare un'impostazione", "campo di testo «Trova un'impostazione»"),
    ("Impostazioni", IMPOSTAZIONI, "il pannello di controllo", "0"),
    ("Impostazioni", IMPOSTAZIONI, "la stampante", "0"),
    ("Meteo Bologna - Microsoft Edge", EDGE, "la barra degli indirizzi", "campo di testo «Barra degli indirizzi e di ricerca»"),
    ("Meteo Bologna - Microsoft Edge", EDGE, "ricaricare la pagina", "pulsante «Aggiorna»"),
    ("Meteo Bologna - Microsoft Edge", EDGE, "la scheda di Outlook", "scheda «Posta in arrivo - Outlook»"),
    ("Meteo Bologna - Microsoft Edge", EDGE, "aggiungere la pagina ai preferiti",
     "pulsante «Aggiungi questa pagina ai preferiti (Ctrl+D)»"),
    ("Meteo Bologna - Microsoft Edge", EDGE, "le previsioni dei prossimi giorni", "link «Previsioni 15 giorni»"),
    ("Meteo Bologna - Microsoft Edge", EDGE, "aprire una nuova scheda", "pulsante «Nuova scheda»"),
    ("Meteo Bologna - Microsoft Edge", EDGE, "scaricare il file", "0"),
    ("Meteo Bologna - Microsoft Edge", EDGE, "la scheda di YouTube", "0"),
    ("GESTIONALE", GESTIONALE, "il pulsante per registrare nuove ore", "scritta «Nuova registrazione»"),
    ("GESTIONALE", GESTIONALE, "salvare la registrazione", "scritta «Salva»"),
    ("GESTIONALE", GESTIONALE, "il campo del numero di ticket", "scritta «N. ticket»"),
    ("GESTIONALE", GESTIONALE, "l'elenco dei ticket", "scritta «Ticket»"),
    ("GESTIONALE", GESTIONALE, "esportare in Excel", "0"),
    ("GESTIONALE", GESTIONALE, "il cliente del ticket", "0"),
    ("Calcolatrice", CALCOLATRICE, "il tasto per moltiplicare", "pulsante «Moltiplica per»"),
    ("Calcolatrice", CALCOLATRICE, "il segno uguale", "pulsante «Uguale a»"),
    ("Calcolatrice", CALCOLATRICE, "il tasto 7", "pulsante «Sette»"),
    ("Calcolatrice", CALCOLATRICE, "la radice quadrata", "0"),
]


def ufficiali() -> list[tuple[str, list[str], str, str]]:
    from bench_decider import CASES
    from banco_llm.decisioni import _DECISIONI

    out = []
    for titolo, obiettivo, giusta, etichette in [*CASES, *_DECISIONI]:
        out.append((titolo, etichette, obiettivo, etichette[int(giusta) - 1] if giusta != "0" else "0"))
    return out


def opzioni_di(etichette: list[str]) -> dict[str, str]:
    """Come screen._resolve: numeri dei controlli e «nessuno di questi»."""
    o = {str(i + 1): e for i, e in enumerate(etichette)}
    o["0"] = "nessuno di questi"
    return o


def prova(casi, dettagli: bool = False) -> dict:
    decisi = errori = 0
    tempi, sbagli = [], []
    for titolo, etichette, obiettivo, giusta in casi:
        opzioni = opzioni_di(etichette)
        s = scelta.scegli(obiettivo, opzioni, titolo)
        tempi.append(s.ms)
        scelto = opzioni.get(s.scelta) if s.scelta else None
        if scelto:
            decisi += 1
            if scelto != giusta:
                errori += 1
                sbagli.append(f"{obiettivo} -> {scelto} (giusta: {giusta})")
        if dettagli:
            segno = "--" if not scelto else ("ok" if scelto == giusta else "NO")
            print(f"  {segno} {obiettivo[:44]:44s} {(scelto or '')[:44]:44s} {s.motivo[:60]}")
    return {"casi": len(casi), "decisi": decisi, "errori": errori, "tempi": tempi, "sbagli": sbagli}


def griglia(insiemi) -> None:
    """Perché il modello di significato non si usa: dove sta la risposta giusta nell'ordine dei
    candidati, ordinati in modi diversi (conterebbe se al decisore si dessero solo i primi k), e
    quanto il primo stacca il secondo."""
    import math

    import numpy as np

    from grillo import screen

    t0 = time.perf_counter()
    emb = instrada.Embedding()  # «query: » da tutte e due le parti, come in instrada.py
    print(f"Modello caricato in {time.perf_counter() - t0:.1f} s")

    def per_parole(obiettivo, etichette):
        """Parole in comune pesate per rarità tra i candidati: «Costa», che ha uno solo, conta più di «chat»."""
        ha = [scelta.in_comune(obiettivo, e) for e in etichette]
        peso = {w: math.log(1 + len(ha) / sum(w in h for h in ha)) for h in ha for w in h}
        totale = sum(peso.values()) or 1.0
        return np.array([sum(peso[w] for w in h) / totale for h in ha])

    def per_similarity(obiettivo, etichette):  # quello di screen._resolve
        nomi = [re.sub(r"^.*?«(.*)»$", r"\1", e) for e in etichette]
        return np.array([screen._similarity(obiettivo, screen.Control(0, "", n, (0, 0, 0, 0), None)) for n in nomi])

    def significato(obiettivo, etichette):
        return emb([re.sub(r"[«»]", " ", e) for e in etichette]) @ emb([obiettivo])[0]

    ordini = {"screen._similarity (prima)": per_similarity, "parole pesate per rarità": per_parole}
    for peso in (0.0, 0.25, 0.5, 1.0):
        ordini[f"e5 + {peso} × parole"] = (lambda p: lambda o, e: significato(o, e) + p * per_parole(o, e))(peso)
    for nome_ordine, punteggio in ordini.items():
        righe = []
        for nome, casi in insiemi.items():
            posti, stacchi = [], []
            for titolo, etichette, obiettivo, giusta in casi:
                if giusta in ("0", "?"):
                    continue
                p = punteggio(obiettivo, etichette)
                ordine = list(np.argsort(-p, kind="stable"))
                posti.append(ordine.index(etichette.index(giusta)) + 1)
                stacchi.append(float(p[ordine[0]] - p[ordine[1]]))
            righe.append(f"{nome} {sum(x <= 1 for x in posti)}/{sum(x <= 3 for x in posti)}/"
                         f"{sum(x <= 5 for x in posti)} su {len(posti)} (peggiore {max(posti)}, "
                         f"stacco mediano {statistics.median(stacchi):.3f})")
        print(f"{nome_ordine:28s} prime 1/3/5: " + "; ".join(righe))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dettagli", action="store_true")
    ap.add_argument("--griglia", action="store_true")
    a = ap.parse_args()
    insiemi = {"ufficiali": ufficiali(), "taratura": TARATURA}
    if a.griglia:  # solo qui serve il modello: la scelta non lo usa
        griglia(insiemi)
        return
    for nome, casi in insiemi.items():
        print(f"== {nome}")
        scelta._parole.cache_clear()
        scelta.stessa.cache_clear()  # primo giro con le etichette nuove, il secondo già viste
        r = prova(casi, a.dettagli)
        caldi = prova(casi)["tempi"]
        senza = sum(1 for c in casi if c[3] in ("0", "?"))
        print(f"{nome}: {r['decisi']}/{r['casi']} decisi in locale, {r['errori']} sbagliati "
              f"({senza} casi senza risposta giusta o ambigui). Tempo: mediana {statistics.median(r['tempi']):.1f} ms "
              f"(max {max(r['tempi']):.1f}) con le etichette nuove, {statistics.median(caldi):.1f} ms già viste")
        for s in r["sbagli"]:
            print(f"  SBAGLIATO: {s}")


if __name__ == "__main__":
    main()
