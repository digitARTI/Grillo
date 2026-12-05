# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Scelta locale del controllo da usare, prima del decisore in rete (decider.py).

Quando clicca riceve un controllo descritto a parole e il nome non basta (screen._resolve), i
candidati vanno al decisore, cioè a un modello in rete: da 1 a 5 secondi, a volte 30. Qui si
prova prima sul PC, in meno di 10 ms anche con 600 controlli.

Si sceglie da soli solo quando un candidato, e uno solo, «spiega» l'obiettivo:
- ogni parola di contenuto dell'obiettivo sta nella sua etichetta (anche con un'altra desinenza:
  «inoltrare» e «Inoltra»). Non servono i tipi di controllo e i verbi generici (pulsante, apri...),
  gli oggetti generici (mail, messaggio, file...) e le parole del titolo della finestra;
- almeno una di quelle parole non è generica: «apri la mail» non dice quale;
- se lo spiegano in più d'uno, vince chi ha anche le altre parole dell'obiettivo (il titolo, il
  tipo di controllo): «chiudi la scheda di YouTube» in Chrome è «Chiudi scheda YouTube», non
  «Chiudi scheda Gmail». A parità decide il modello in rete.
Se nessun candidato spiega l'obiettivo («la chat con Paolo Neri» senza Paolo tra i candidati),
decide il modello in rete, come prima: può rispondere «nessuno di questi», la scelta locale no.
Un clic sbagliato fatto con sicurezza è peggio di un secondo di attesa.

Il modello di significato dei comandi detti (multilingual-e5-small, instrada.py) qui non si usa,
anche se la ricerca lo prevedeva (PROGETTO_SCREEN_READER.md, sezione 5). Misurato il 18/11/2026
(tools/bench_scelta.py --griglia): i candidati stanno tutti tra 0,80 e 0,95, il primo stacca il
secondo di 0,005-0,06 anche quando è sbagliato, e le voci lunghe finiscono in fondo («la chat con
Mario» mette «Mario Rossi, Ci sei domani?, 10:02» sedicesima su venti). Messo in ordine con le
parole migliora poco l'ordine dei candidati, e dare al decisore solo i primi 5 ha fatto peggio
(11 giuste su 17 e 3 timeout, contro 14 su 18 con tutti).
"""

import functools
import os
import re
import time
from dataclasses import dataclass

from .i18n import current_language
from .languages import profile

# Acceso o spento: l'impostazione «intelligenti.scelta_locale» se c'è, se no GRILLO_SCELTA_LOCALE
# (1/0), se no PREDEFINITA. Accesa: nella suite (^s-decisore × 2) stesso esito con 8 chiamate al
# decisore invece di 24, nessuna scelta locale sbagliata sui 92 casi di bench_scelta, compiti del
# livello 3 invariati.
PREDEFINITA = True

_ACCENTI = str.maketrans("àáèéìíòóùú", "aaeeiioouu")
# Le parole che non dicono quale controllo (articoli, preposizioni, congiunzioni) e quelle generiche,
# che non servono e non bastano (tipi di controllo, verbi e oggetti generici: li hanno in tanti), sono
# quelle della lingua: grillo/languages, control_stopwords e control_generic.


def attiva() -> bool:
    try:
        from .impostazioni import SCHEMA, leggi

        if "intelligenti.scelta_locale" in SCHEMA:
            return bool(leggi("intelligenti.scelta_locale"))
    except Exception:
        pass
    v = os.environ.get("GRILLO_SCELTA_LOCALE")
    return PREDEFINITA if v is None else v.strip().lower() not in ("", "0", "no", "false")


def parole(testo: str) -> tuple[str, ...]:
    return _parole(testo, current_language())


@functools.lru_cache(maxsize=20_000)  # le etichette tornano uguali a ogni lettura della finestra
def _parole(testo: str, lingua: str) -> tuple[str, ...]:
    # Anche le parole dell'inglese: l'obiettivo lo scrive il modello, che legge prompt in inglese.
    vuote = profile(lingua).control_stopwords | profile("en").control_stopwords
    testo = testo.lower().translate(_ACCENTI)
    return tuple(w for w in re.findall(r"[a-z]+|\d+", testo) if w.isdigit() or (len(w) > 1 and w not in vuote))


@functools.lru_cache(maxsize=50_000)
def stessa(a: str, b: str) -> bool:
    """La stessa parola, anche con un'altra desinenza: «inoltrare» e «inoltra», «registrare» e
    «registrazione», «dispositivo» e «dispositivi»; non «commerciale» e «commenti», né «ora» e «ore»."""
    if a == b:
        return True
    if a.isdigit() or b.isdigit():
        return False
    corta = min(len(a), len(b))
    if corta < 5:  # parole corte: solo il plurale («team» e «teams»)
        return abs(len(a) - len(b)) == 1 and (a.startswith(b) or b.startswith(a))
    return len(os.path.commonprefix([a, b])) >= max(5, corta - 2)


def in_comune(obiettivo: str, etichetta: str) -> set[str]:
    """Le parole dell'obiettivo che stanno nell'etichetta."""
    sue = parole(etichetta)
    return {w for w in parole(obiettivo) if any(stessa(w, x) for x in sue)}


@dataclass
class Scelta:
    scelta: str | None  # l'id scelto, None se deve decidere il modello in rete
    motivo: str         # perché non si è scelto da soli (per il diario)
    ms: float


def scegli(obiettivo: str, opzioni: dict[str, str], finestra: str = "") -> Scelta:
    """Il controllo per obiettivo tra le opzioni (id -> etichetta), se lo si può dire con sicurezza.
    finestra: il titolo, le cui parole possono mancare nell'etichetta. L'opzione «nessuno di questi»
    non si considera."""
    t0 = time.perf_counter()
    ids = [i for i in opzioni if i != "0"]  # «0»: nessuno di questi (decider.NONE_OF_THESE)
    if not ids or not obiettivo.strip():
        return Scelta(None, "nothing to compare", 0.0)
    ha = {i: in_comune(obiettivo, opzioni[i]) for i in ids}
    titolo = parole(finestra)
    generiche = profile().control_generic | profile("en").control_generic
    distinguono = [w for w in dict.fromkeys(parole(obiettivo)) if w not in generiche]
    servono = [w for w in distinguono if not any(stessa(w, t) for t in titolo)]
    # Chi spiega l'obiettivo: ha tutte le parole che servono e almeno una che non sia generica.
    spiegano = [i for i in ids if all(w in ha[i] for w in servono) and ha[i] & set(distinguono)]
    # Tra questi, chi ha tutte le parole degli altri e qualcuna in più.
    meglio = [i for i in spiegano if all(ha[j] < ha[i] for j in spiegano if j != i)]
    if not spiegano:
        senza = [w for w in servono if not any(w in ha[i] for i in ids)]
        motivo = (f"words no candidate has: {', '.join(senza[:4])}" if senza
                  else "no candidate has all the words" if servono else "no word that tells them apart")
    elif not meglio:
        motivo = f"{len(spiegano)} candidates with the same words"
    else:
        motivo = ""
    return Scelta(None if motivo else meglio[0], motivo, (time.perf_counter() - t0) * 1000)
