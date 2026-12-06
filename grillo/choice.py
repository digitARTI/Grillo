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

Il modello di significato dei comandi detti (multilingual-e5-small, route.py) qui non si usa,
anche se la ricerca lo prevedeva (PROGETTO_SCREEN_READER.md, sezione 5). Misurato il 18/11/2026
(tools/bench_choice.py --griglia): i candidati stanno tutti tra 0,80 e 0,95, il primo stacca il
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

# Acceso o spento: l'impostazione «smart.local_choice» se c'è, se no GRILLO_LOCAL_CHOICE
# (o GRILLO_SCELTA_LOCALE, il nome della 0.1.x) (1/0), se no PREDEFINITA. Accesa: nella suite (^s-decisore × 2) stesso esito con 8 chiamate al
# decisore invece di 24, nessuna scelta locale sbagliata sui 92 casi di bench_scelta, compiti del
# livello 3 invariati.
DEFAULT = True

_ACCENTS = str.maketrans("àáèéìíòóùú", "aaeeiioouu")
# Le parole che non dicono quale controllo (articoli, preposizioni, congiunzioni) e quelle generiche,
# che non servono e non bastano (tipi di controllo, verbi e oggetti generici: li hanno in tanti), sono
# quelle della lingua: grillo/languages, control_stopwords e control_generic.


def activate() -> bool:
    try:
        from .settings import SCHEMA, read

        if "smart.local_choice" in SCHEMA:
            return bool(read("smart.local_choice"))
    except Exception:
        pass
    v = os.environ.get("GRILLO_LOCAL_CHOICE", os.environ.get("GRILLO_SCELTA_LOCALE"))
    return DEFAULT if v is None else v.strip().lower() not in ("", "0", "no", "false")


def words(text: str) -> tuple[str, ...]:
    return _words(text, current_language())


@functools.lru_cache(maxsize=20_000)  # le etichette tornano uguali a ogni lettura della finestra
def _words(text: str, language: str) -> tuple[str, ...]:
    # Anche le parole dell'inglese: l'obiettivo lo scrive il modello, che legge prompt in inglese.
    empty_ones = profile(language).control_stopwords | profile("en").control_stopwords
    text = text.lower().translate(_ACCENTS)
    return tuple(w for w in re.findall(r"[a-z]+|\d+", text) if w.isdigit() or (len(w) > 1 and w not in empty_ones))


@functools.lru_cache(maxsize=50_000)
def same_word(a: str, b: str) -> bool:
    """La stessa parola, anche con un'altra desinenza: «inoltrare» e «inoltra», «registrare» e
    «registrazione», «dispositivo» e «dispositivi»; non «commerciale» e «commenti», né «ora» e «ore»."""
    if a == b:
        return True
    if a.isdigit() or b.isdigit():
        return False
    short = min(len(a), len(b))
    if short < 5:  # parole corte: solo il plurale («team» e «teams»)
        return abs(len(a) - len(b)) == 1 and (a.startswith(b) or b.startswith(a))
    return len(os.path.commonprefix([a, b])) >= max(5, short - 2)


def in_common(goal: str, label: str) -> set[str]:
    """Le parole dell'obiettivo che stanno nell'etichetta."""
    own = words(label)
    return {w for w in words(goal) if any(same_word(w, x) for x in own)}


@dataclass
class Choice:
    choice: str | None  # l'id scelto, None se deve decidere il modello in rete
    reason: str         # perché non si è scelto da soli (per il diario)
    ms: float


def choose(goal: str, options: dict[str, str], window: str = "") -> Choice:
    """Il controllo per obiettivo tra le opzioni (id -> etichetta), se lo si può dire con sicurezza.
    finestra: il titolo, le cui parole possono mancare nell'etichetta. L'opzione «nessuno di questi»
    non si considera."""
    t0 = time.perf_counter()
    ids = [i for i in options if i != "0"]  # «0»: nessuno di questi (decider.NONE_OF_THESE)
    if not ids or not goal.strip():
        return Choice(None, "nothing to compare", 0.0)
    ha = {i: in_common(goal, options[i]) for i in ids}
    title = words(window)
    generic = profile().control_generic | profile("en").control_generic
    distinguishing = [w for w in dict.fromkeys(words(goal)) if w not in generic]
    needed = [w for w in distinguishing if not any(same_word(w, t) for t in title)]
    # Chi spiega l'obiettivo: ha tutte le parole che servono e almeno una che non sia generica.
    explain = [i for i in ids if all(w in ha[i] for w in needed) and ha[i] & set(distinguishing)]
    # Tra questi, chi ha tutte le parole degli altri e qualcuna in più.
    better = [i for i in explain if all(ha[j] < ha[i] for j in explain if j != i)]
    if not explain:
        without = [w for w in needed if not any(w in ha[i] for i in ids)]
        reason = (f"words no candidate has: {', '.join(without[:4])}" if without
                  else "no candidate has all the words" if needed else "no word that tells them apart")
    elif not better:
        reason = f"{len(explain)} candidates with the same words"
    else:
        reason = ""
    return Choice(None if reason else better[0], reason, (time.perf_counter() - t0) * 1000)
