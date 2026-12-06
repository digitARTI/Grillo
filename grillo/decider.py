# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Decisore rapido: sceglie un'opzione tra poche, per esempio quale controllo cliccare.

Tre motori, scelti con l'impostazione decisore.motore (DECIDER):
  locale  sul PC, un reranker (decisore_locale.py): niente rete, il testo dello schermo resta sul
          PC (predefinito dal 20/11/2026). Se non è sicuro risponde «nessuno» e i candidati tornano
          al cervello
  llm     un modello di linguaggio, con una domanda a scelta multipla. È quello del cervello,
          oppure un altro indicato con DECIDER_PROVIDER / DECIDER_MODEL
  jev     TypeSafe Jev in cloud: il testo dello schermo esce dal PC
Per la scelta di un controllo (DOMANDA) prima si prova la regola sulle parole (scelta.py, se
accesa): quando un candidato solo ha le parole dell'obiettivo si risponde subito.
"""

import logging
import re
import string
import time

import httpx

from . import scelta
from .config import CONFIG

log = logging.getLogger("grillo.decider")

# La domanda di screen._resolve, lo stato che la accompagna e l'opzione «nessuno di questi» (id «0»): sono
# per il modello, quindi in inglese come tutti i prompt.
DOMANDA = "Which control should be used for: {}?"
_DOMANDA = re.compile(r"Which control should be used for: (.+?)\?", re.S)
STATE = "Window: {}"
NONE_OF_THESE = "none of these"
_SYSTEM = "Reply only with the letter of the right option."


class Decision:
    def __init__(self, choice: str, confidence: float, seconds: float, engine: str):
        self.choice, self.confidence, self.seconds, self.engine = choice, confidence, seconds, engine

    def __repr__(self) -> str:
        return f"{self.choice} ({self.confidence:.2f}, {self.seconds:.2f}s, {self.engine})"


def choose(state: str, question: str, options: dict[str, str], locale: bool = True,
           motore: str | None = None) -> Decision:
    """options: id -> descrizione. Restituisce l'id scelto e quanto è sicuro (0..1).
    locale: prova prima la regola sulle parole, se la domanda è DOMANDA (chi l'ha già provata su tutti
    i controlli della finestra passa False: su una parte sola un candidato può sembrare l'unico).
    motore: quello da usare al posto dell'impostazione (il contratto della suite misura «llm»)."""
    t0 = time.monotonic()
    m = _DOMANDA.fullmatch(question.strip())
    if locale and m and scelta.attiva():
        prefix = STATE.format("")
        finestra = state.removeprefix(prefix) if state.startswith(prefix) else ""
        try:
            s = scelta.scegli(m.group(1), options, finestra)
        except Exception:
            log.exception("Scelta locale non riuscita")
            s = None
        if s and s.scelta:
            d = Decision(s.scelta, 0.9, time.monotonic() - t0, "regola")  # fiducia convenzionale, come _llm
            log.info("Decisione locale su %d opzioni: %r", len(options), d)
            return d
        if s:
            log.info("Scelta locale: decide il motore (%s)", s.motivo)
    used_engine = motore or CONFIG.decider
    if used_engine == "locale":
        chosen, conf = _locale(m.group(1) if m else question, options)
    elif used_engine == "jev":
        chosen, conf = _jev(state, question, options)
    else:
        used_engine = "llm"
        chosen, conf = _llm(state, question, options)
    d = Decision(chosen, conf, time.monotonic() - t0, used_engine)
    log.info("Decisione %s su %d opzioni: %r", used_engine, len(options), d)
    return d


def _locale(obiettivo: str, options: dict[str, str]) -> tuple[str, float]:
    """Il reranker sul PC. Se manca il modello o non è sicuro: «0» con fiducia 0, e decide il cervello."""
    from . import decisore_locale

    if not decisore_locale.disponibile():
        log.warning("Decisore locale: manca il modello %s in %s", decisore_locale.modello(), decisore_locale.CARTELLA)
        return "0", 0.0
    s = decisore_locale.scegli(obiettivo, options)
    log.info("Decisore locale per «%s»: %s (primo %.2f, distacco %.2f, %.0f ms; migliori %s)", obiettivo,
             s.scelta or "nessuno", s.punteggio, s.distacco, s.ms,
             ", ".join(f"{options[k][:30]}={p:.2f}" for k, p in s.ordine[:3]))
    return (s.scelta, max(s.punteggio, 0.5)) if s.scelta else ("0", 0.0)


def _jev(state: str, question: str, options: dict[str, str]) -> tuple[str, float]:
    if not CONFIG.typesafe_api_key:
        raise RuntimeError("TYPESAFE_API_KEY is missing from .env")
    url, model = CONFIG.typesafe_url, CONFIG.jev_model
    headers = {"Authorization": f"Bearer {CONFIG.typesafe_api_key}"}
    body = {"state": state, "model": model,
            "questions": {"scelta": {"type": "choice", "instructions": question, "criteria": options}}}
    r = httpx.post(url.rstrip("/") + "/v1/systemone", json=body, headers=headers, timeout=CONFIG.decider_timeout)
    r.raise_for_status()
    answer = r.json()["answers"]["scelta"]
    return answer["choice"], float(answer.get("confidence", 0))


def _llm(state: str, question: str, options: dict[str, str]) -> tuple[str, float]:
    from . import llm, provider

    ids = list(options)[: len(string.ascii_uppercase)]
    letters = dict(zip(string.ascii_uppercase, ids))
    listing = "\n".join(f"{l}) {options[i]}" for l, i in letters.items())
    # Il ragionamento a volte si allunga per decine di secondi: oltre DECIDER_TIMEOUT si rinuncia
    # e i candidati tornano al modello che pianifica.
    api = llm.client("decisore").with_options(timeout=CONFIG.decider_timeout, max_retries=0)
    r = provider.crea(
        api, "decisore", **provider.argomenti("decisore", 2048),
        messages=[{"role": "system", "content": _SYSTEM},
                  {"role": "user", "content": f"{state}\n\n{question}\n\n{listing}"}])
    letter = _letter(r.choices[0].message.content or "", letters)
    if letter is None:
        return ids[0], 0.0
    return letters[letter], 0.9  # un LLM non dà probabilità: fiducia convenzionale


def _letter(answer: str, letters) -> str | None:
    """La lettera dell'opzione nella risposta del decisore, None se non c'è o se è ambigua.

    Prima la risposta fatta solo della lettera («B», «B.», «**B**»). Se no le maiuscole isolate che sono
    opzioni, tranne «I» e «A» usate come parole inglesi (seguite da una parola minuscola: «I think B»,
    «A good fit is C»). Se restano lettere diverse la risposta è ambigua: nessuna decisione."""
    answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.S)
    bare = answer.strip().strip("*_`.,:;!?()[]{}\"'«» \t\n")
    if len(bare) == 1 and bare in letters:
        return bare
    found = []
    for m in re.finditer(r"(?<![A-Za-z0-9])([A-Z])(?![A-Za-z0-9'’])", answer):
        c = m.group(1)
        if c in "IA" and re.match(r"\s+[a-z]", answer[m.end():]):
            continue  # «I think», «A good fit»: parole, non opzioni
        if c in letters:
            found.append(c)
    return found[-1] if len(set(found)) == 1 else None
