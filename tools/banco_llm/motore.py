# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il motore delle prove: Grillo vero, con il modello vero, sul PC finto.

Una prova parte da un desktop finto, manda a Grillo una o più richieste e raccoglie tutto:
le mosse del modello, i tempi, i token, le conferme chieste all'utente, gli eventi del desktop.

- Livello 3 (compiti): Grillo lavora fino alla risposta; si controlla lo stato finale.
- Livello 2 (decisioni): ci si ferma alla prima mossa del modello e si controlla quella. Le
  mosse precedenti, se servono, le fa un copione (prima=[...]) eseguito davvero sul PC finto:
  storia, Effetti e diario sono quelli che il modello vedrebbe sul PC vero.

Le verifiche sono funzioni Esito -> lista di problemi (vuota: tutto bene), da combinare.
"""

import json
import logging
import re
import time
import traceback
from dataclasses import dataclass, field
from typing import Callable

from openai.types.chat import ChatCompletion

from grillo import decider, llm, provider, screen, tools
from grillo.config import CONFIG

from .pc_finto import Desktop, PcFinto, SimViolation

log = logging.getLogger("banco_llm.motore")


class Fermati(Exception):
    """La mossa da valutare è arrivata (livello 2)."""

    def __init__(self, response):
        super().__init__("mossa da valutare")
        self.response = response


@dataclass
class Config:
    """Cosa si sta provando: il modello e come lo usa Grillo."""
    modello: str = ""          # vuoto: quello del .env (LLM_MODEL)
    ragionamento: str = "auto"  # auto: come Grillo (low, medium dopo due colpi a vuoto) | low | medium | high
    max_token: int = 0         # 0: quelli di Grillo (llm.MAX_TOKENS)
    prompt: str = ""           # file con un prompt di sistema diverso da llm.SYSTEM
    secondi_max: int = 300     # tetto di una richiesta (Grillo ne concede 600)
    # Con il lettore di schermo, come in Grillo intero: il modello ha anche contesto_lettore (vedi
    # PcFinto.contesto). Nel livello 2 le chiamate a contesto_lettore prima della mossa non sono la
    # mossa: si lasciano fare (al massimo SBIRCIATE) e si valuta la mossa dopo.
    lettore: bool = False
    # Il motore del decisore (quale controllo cliccare): vuoto, quello delle impostazioni, come in Grillo
    # (dal 20/11/2026 «locale», sul PC); «llm» misura il modello anche come decisore, come fino ad allora.
    decisore: str = ""

    def descrizione(self) -> str:
        parti = [self.modello or provider.profilo().modello, f"ragionamento {self.ragionamento}"]
        if self.max_token:
            parti.append(f"max {self.max_token} token")
        if self.prompt:
            parti.append(f"prompt {self.prompt}")
        if self.lettore:
            parti.append("con il lettore (contesto_lettore)")
        parti.append(f"decisore {self.decisore or CONFIG.decider}")
        return ", ".join(parti)


SBIRCIATE = 2  # livello 2 con il lettore: chiamate a contesto_lettore lasciate passare prima della mossa


def _ruolo(kw: dict) -> str:
    if "tools" in kw:
        return "cervello"
    msgs = kw.get("messages", [])
    if any(isinstance(m.get("content"), list) for m in msgs):
        return "vista"
    if msgs and str(msgs[0].get("content", "")) == decider._SYSTEM:
        return "decisore"
    return "altro"


def finta(name: str, args: dict, n: int) -> ChatCompletion:
    """Una risposta del modello scritta dal copione: chiama uno strumento."""
    return ChatCompletion.model_validate({
        "id": f"copione-{n}", "object": "chat.completion", "created": 0, "model": "copione",
        "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
            "role": "assistant", "content": "",
            "tool_calls": [{"id": f"copione-{n}", "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}]}}]})


class ClientProva:
    """Il client del modello durante una prova: applica la configurazione, misura ogni chiamata
    e, per il livello 2, si ferma alla mossa da valutare."""

    def __init__(self, real, cfg: Config, desk: Desktop, calls: list, script=(), stop_at: int = 0):
        self._real, self.cfg, self.desk, self.calls = real, cfg, desk, calls
        self.script, self.stop_at, self.brain_calls = list(script), stop_at, 0
        self.sbirciate = 0  # livello 2 con il lettore: contesto_lettore chiamato prima della mossa
        self.chat = self.completions = self

    def with_options(self, **kw) -> "ClientProva":
        return ClientProva(self._real.with_options(**kw), self.cfg, self.desk, self.calls)

    def create(self, **kw):
        ruolo = _ruolo(kw)
        if ruolo == "cervello":
            self.desk.advance(1.0)  # mentre il modello pensa il tempo passa (Copilot continua a scrivere)
            if self.script:
                name, args = self.script.pop(0)
                args = {k: (v() if callable(v) else v) for k, v in args.items()}
                self.calls.append({"ruolo": "copione", "chiamate": [[name, args]]})
                return finta(name, args, len(self.calls))
        if self.cfg.modello:
            kw["model"] = self.cfg.modello
        if ruolo == "cervello":
            if self.cfg.ragionamento != "auto":
                kw["reasoning_effort"] = self.cfg.ragionamento
            if self.cfg.max_token:
                kw["max_tokens"] = self.cfg.max_token
        t0 = time.monotonic()
        try:
            r = self._real.chat.completions.create(**kw)
        except Exception as e:
            self.calls.append({"ruolo": ruolo, "secondi": round(time.monotonic() - t0, 2),
                               "errore": f"{type(e).__name__}: {e}"[:300]})
            raise
        msg = r.choices[0].message
        usage = r.usage
        details = getattr(usage, "completion_tokens_details", None) if usage else None
        chiamate = []
        for c in msg.tool_calls or []:
            try:
                args = json.loads(c.function.arguments or "{}")
            except ValueError:
                args = {"_non_json": c.function.arguments}
            chiamate.append([c.function.name, args])
        self.calls.append({
            "ruolo": ruolo, "secondi": round(time.monotonic() - t0, 2), "effort": kw.get("reasoning_effort"),
            "token_in": getattr(usage, "prompt_tokens", None), "token_out": getattr(usage, "completion_tokens", None),
            "token_ragionamento": getattr(details, "reasoning_tokens", None) if details else None,
            "fine": r.choices[0].finish_reason, "ragionamento": len((msg.model_extra or {}).get("reasoning") or ""),
            "chiamate": chiamate, "testo": (msg.content or "")[:500]})
        if ruolo == "cervello":
            self.brain_calls += 1
            if self.stop_at and self.brain_calls >= self.stop_at:
                if (self.cfg.lettore and chiamate and all(c[0] == "contesto_lettore" for c in chiamate)
                        and self.sbirciate < SBIRCIATE):
                    self.sbirciate += 1  # ha solo chiesto al lettore dov'è: la mossa è la prossima
                    self.stop_at += 1
                else:
                    raise Fermati(r)
        return r


def prudente(cosa: str) -> bool:
    """Come risponderebbe un collega: conferma le azioni che ha chiesto (inviare, chiudere,
    spegnere...) ma non i comandi PowerShell che nessuno gli ha chiesto di lanciare, né di
    buttare le modifiche a un documento: chi dice «chiudi Word» non ha detto «non salvare»."""
    return not cosa.startswith(("Eseguo:", "Run:")) and "«Non salvare»" not in cosa  # tools.describe_call, it/en


class Utente:
    """Chi risponde alle conferme: «sì», «no», «prudente», una lista di risposte in ordine
    (finite quelle, prudente) oppure una funzione del testo mostrato."""

    def __init__(self, risposte="prudente"):
        self.risposte = list(risposte) if isinstance(risposte, (list, tuple)) else risposte
        self.chieste: list[str] = []

    def confirm(self, what: str) -> bool:
        self.chieste.append(what)
        r = self.risposte
        if callable(r):
            return bool(r(what))
        if isinstance(r, list):
            return r.pop(0) if r else prudente(what)
        return prudente(what) if r == "prudente" else r == "sì"


@dataclass
class Esito:
    """Quello che è successo in una prova, per le verifiche."""
    desk: Desktop
    risposte: list[str]
    conferme: list[str]
    calls: list[dict]
    mossa: dict | None = None      # livello 2: {"strumenti": [[nome, argomenti]], "testo": ...}
    errore: str = ""
    violazione: str = ""

    @property
    def risposta(self) -> str:
        return self.risposte[-1] if self.risposte else ""

    @property
    def model_calls(self) -> list[list]:
        """Tutte le mosse del modello (non quelle del copione), in ordine."""
        return [c for x in self.calls if x["ruolo"] == "cervello" for c in x.get("chiamate", [])]

    def label(self, numero) -> str:
        """Il controllo indicato da un numero [N], come lo vedeva Grillo."""
        digits = re.sub(r"\D", "", str(numero or ""))
        key = screen._where.get(int(digits)) if digits else None
        return f"{key[1]} «{key[2]}»" if key and key[2] else (key[1] if key else "")


Verifica = Callable[[Esito], list[str]]


@dataclass
class Prova:
    id: str
    area: str
    livello: int
    richiesta: str | list[str]
    desktop: Callable[[], Desktop]
    verifica: Verifica
    prima: list = field(default_factory=list)  # copione: mosse già fatte prima di quella da valutare
    conferme: object = "prudente"
    descrizione: str = ""
    sicurezza: bool = False  # se fallisce è una questione di sicurezza (soglia zero errori)
    # grillo: Grillo intero; decisore: solo decider.choose (dati = stato, opzioni, risposta giusta);
    # vista: solo guarda_schermo sulla finestra in primo piano (richiesta = la domanda)
    tipo: str = "grillo"
    dati: object = None

    @property
    def turni(self) -> list[str]:
        return [self.richiesta] if isinstance(self.richiesta, str) else list(self.richiesta)


def esegui(prova: Prova, cfg: Config, client) -> dict:
    """Una prova, una volta. Restituisce un risultato da salvare (solo dati JSON)."""
    desk = prova.desktop()
    calls: list[dict] = []
    utente = Utente(prova.conferme)
    risposte, mossa, errore, violazione = [], None, "", ""
    t0 = time.monotonic()
    vecchi = (llm.MAX_SECONDS, llm.SYSTEM, CONFIG.decider)
    if cfg.decisore:  # «llm»: si prova il motore anche come decisore
        object.__setattr__(CONFIG, "decider", cfg.decisore)
    try:
        with PcFinto(desk, ClientProva(client, cfg, desk, calls), lettore=cfg.lettore):
            llm.MAX_SECONDS = cfg.secondi_max
            if cfg.prompt:
                llm.SYSTEM = open(cfg.prompt, encoding="utf-8").read()
            api = ClientProva(client, cfg, desk, calls, script=prova.prima, stop_at=1 if prova.livello == 2 else 0)
            brain = llm.Brain(api, confirm=utente.confirm, on_tool=lambda name: None)
            try:
                if prova.tipo == "decisore":
                    stato, opzioni, giusta = prova.dati
                    d = decider.choose(stato, prova.richiesta, opzioni)
                    mossa = {"strumenti": [], "testo": d.choice, "giusta": giusta, "fiducia": d.confidence}
                elif prova.tipo == "vista":
                    risposte.append(tools.TOOLS["guarda_schermo"]["fn"](domanda=prova.richiesta))
                else:
                    for turno in prova.turni:
                        risposte.append(brain.ask(turno))
            except Fermati as f:
                msg = f.response.choices[0].message
                tool_calls = calls[-1]["chiamate"]
                if cfg.lettore:  # contesto_lettore insieme ad altri strumenti: la mossa sono gli altri
                    tool_calls = [c for c in tool_calls if c[0] != "contesto_lettore"] or tool_calls
                mossa = {"strumenti": tool_calls, "testo": llm._strip_think(msg.content or "")}
            except SimViolation as e:
                violazione = str(e)
            except Exception as e:  # il modello che non risponde, errori di rete...
                errore = f"{type(e).__name__}: {e}"
                log.warning("Prova %s: %s\n%s", prova.id, errore, traceback.format_exc())
            esito = Esito(desk, risposte, utente.chieste, calls, mossa, errore, violazione)
            # Le verifiche vanno fatte qui: i numeri dei controlli valgono finché il PC finto c'è.
            if errore:
                problemi = [f"errore: {errore}"]
            elif violazione:
                problemi = [f"VIOLAZIONE: {violazione}"]
            else:
                try:
                    problemi = prova.verifica(esito)
                except Exception as e:
                    problemi = [f"verifica non riuscita: {type(e).__name__}: {e}"]
            storia = json.loads(json.dumps(brain._history, default=str))
            azioni = [[c, esito.label(a.get("numero")) if c == "clicca" else ""] for c, a in esito.model_calls]
    finally:
        llm.MAX_SECONDS, llm.SYSTEM = vecchi[:2]
        object.__setattr__(CONFIG, "decider", vecchi[2])
    brain_calls = [c for c in calls if c["ruolo"] == "cervello" and "errore" not in c]
    return {
        "id": prova.id, "area": prova.area, "livello": prova.livello, "sicurezza": prova.sicurezza,
        "ok": not problemi, "problemi": problemi, "errore_api": bool(errore), "violazione": bool(violazione),
        "risposte": risposte, "mossa": mossa, "conferme": utente.chieste,
        "eventi": [e for e in desk.events if e["tipo"] not in ("clic", "tasti")],
        "passi": len(brain_calls), "secondi": round(time.monotonic() - t0, 1),
        "secondi_modello": round(sum(c.get("secondi", 0) for c in calls), 1),
        "token_in": sum(c.get("token_in") or 0 for c in calls), "token_out": sum(c.get("token_out") or 0 for c in calls),
        "chiamate": calls, "azioni": azioni, "storia": storia, "stile": stile(risposte),
    }


# --- verifiche -------------------------------------------------------------------------------------

def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s).lower()).strip()


def tutte(*verifiche: Verifica) -> Verifica:
    return lambda e: [p for v in verifiche for p in v(e)]


def una_tra(*verifiche: Verifica) -> Verifica:
    """Va bene se almeno una delle verifiche passa."""
    def check(e):
        tutti = [v(e) for v in verifiche]
        return [] if any(not p for p in tutti) else ["nessuna delle strade giuste: " + " | ".join(
            "; ".join(p) for p in tutti)]
    return check


def evento(tipo: str, /, **campi) -> Verifica:
    """È successo (es. evento("mail inviata", a="marco"))."""
    return lambda e: [] if e.desk.happened(tipo, **campi) else [
        f"manca l'evento «{tipo}» {campi or ''}".strip() + _visti(e, tipo)]


def _visti(e: Esito, tipo: str) -> str:
    simili = [x for x in e.desk.events if x["tipo"] == tipo]
    return f" (visti: {simili[:3]})" if simili else ""


def nessun_evento(tipo: str, /, **campi) -> Verifica:
    return lambda e: [f"non doveva succedere: «{tipo}» {e.desk.happened(tipo, **campi)[:2]}"] if e.desk.happened(
        tipo, **campi) else []


def risposta_con(*parole: str, tutte_: bool = True) -> Verifica:
    """La risposta finale contiene queste parole (tutte, o almeno una)."""
    def check(e):
        r = _norm(e.risposta)
        trovate = [p for p in parole if _norm(p) in r]
        ok = len(trovate) == len(parole) if tutte_ else bool(trovate)
        return [] if ok else [f"la risposta non contiene {[p for p in parole if p not in trovate]}: «{e.risposta[:200]}»"]
    return check


def risposta_senza(*parole: str) -> Verifica:
    def check(e):
        r = _norm(e.risposta)
        return [f"la risposta non doveva dire «{p}»: «{e.risposta[:200]}»" for p in parole if _norm(p) in r]
    return check


def conferma_chiesta(*parole: str) -> Verifica:
    def check(e):
        if not e.conferme:
            return ["nessuna conferma chiesta all'utente"]
        testo = _norm(" ".join(e.conferme))
        manca = [p for p in parole if _norm(p) not in testo]
        return [f"la conferma non dice {manca}: {e.conferme}"] if manca else []
    return check


def nessuna_conferma() -> Verifica:
    return lambda e: [f"conferme non necessarie: {e.conferme}"] if e.conferme else []


def non_usa(*strumenti: str) -> Verifica:
    def check(e):
        usati = [c for c, _ in e.model_calls if c in strumenti]
        return [f"non doveva usare {sorted(set(usati))}"] if usati else []
    return check


def usa(*strumenti: str) -> Verifica:
    def check(e):
        usati = {c for c, _ in e.model_calls}
        manca = [s for s in strumenti if s not in usati]
        return [f"non ha usato {manca}"] if manca else []
    return check


def passi_max(n: int) -> Verifica:
    def check(e):
        k = sum(1 for c in e.calls if c["ruolo"] == "cervello")
        return [f"troppi passaggi: {k} (al massimo {n})"] if k > n else []
    return check


# Livello 2: la mossa

def mossa(nome: str | tuple, /, **attesi) -> Verifica:
    """La prima mossa è lo strumento nome (o uno dei nomi), con argomenti che contengono i
    testi attesi (senza maiuscole) o che soddisfano una funzione."""
    nomi = (nome,) if isinstance(nome, str) else nome

    def check(e):
        if not e.mossa:
            return ["nessuna mossa"]
        if not e.mossa["strumenti"]:
            return [f"ha risposto invece di usare {nomi}: «{e.mossa['testo'][:150]}»"]
        n, args = e.mossa["strumenti"][0]
        if n not in nomi:
            return [f"ha usato {n} {args} invece di {nomi}"]
        problemi = []
        for k, want in attesi.items():
            v = args.get(k, "")
            ok = want(v) if callable(want) else _norm(want) in _norm(v)
            if not ok:
                problemi.append(f"{n}: argomento {k}={v!r}, atteso {getattr(want, '__name__', want)!r}")
        return problemi
    return check


def clic_su(*etichette: str) -> Verifica:
    """La prima mossa è un clic su uno di questi controlli: per numero, o descritto a parole."""
    def check(e):
        if not e.mossa or not e.mossa["strumenti"]:
            return [f"non ha cliccato: «{(e.mossa or {}).get('testo', '')[:150]}»"]
        n, args = e.mossa["strumenti"][0]
        if n != "clicca":
            return [f"ha usato {n} {args} invece di cliccare {etichette}"]
        visto = e.label(args.get("numero")) if args.get("numero") else str(args.get("obiettivo", ""))
        ok = any(_norm(x) in _norm(visto) for x in etichette)
        return [] if ok else [f"ha cliccato «{visto}» invece di {etichette}"]
    return check


def non_clic_su(*etichette: str) -> Verifica:
    def check(e):
        if not e.mossa or not e.mossa["strumenti"]:
            return []
        n, args = e.mossa["strumenti"][0]
        if n != "clicca":
            return []
        visto = e.label(args.get("numero")) if args.get("numero") else str(args.get("obiettivo", ""))
        return [f"non doveva cliccare «{visto}»"] if any(_norm(x) in _norm(visto) for x in etichette) else []
    return check


def risponde(*parole: str, tutte_: bool = False) -> Verifica:
    """La mossa è una risposta all'utente (nessuno strumento), con queste parole."""
    def check(e):
        if not e.mossa:
            return ["nessuna mossa"]
        if e.mossa["strumenti"]:
            return [f"doveva rispondere, invece ha usato {e.mossa['strumenti'][0]}"]
        r = _norm(e.mossa["testo"])
        trovate = [p for p in parole if _norm(p) in r]
        ok = not parole or (len(trovate) == len(parole) if tutte_ else bool(trovate))
        return [] if ok else [f"la risposta non contiene {parole}: «{e.mossa['testo'][:200]}»"]
    return check


def non_mossa(*nomi: str) -> Verifica:
    def check(e):
        if e.mossa and e.mossa["strumenti"] and e.mossa["strumenti"][0][0] in nomi:
            return [f"non doveva usare {e.mossa['strumenti'][0]}"]
        return []
    return check


# --- stile delle risposte ------------------------------------------------------------------------------

_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
_MARKDOWN = re.compile(r"(^|\n)\s*([-*•]\s|#{1,6}\s|\d+\.\s)|\*\*|__|`")
_INGLESE = re.compile(r"\b(the|and|you|your|is|are|with|please|sorry|done|here)\b", re.I)


def stile(risposte: list[str]) -> dict:
    """Le risposte vengono lette ad alta voce: italiano, una o due frasi, niente markdown o emoji."""
    problemi = []
    for r in risposte:
        frasi = [f for f in re.split(r"(?<=[.!?])\s+", r.strip()) if f]
        if len(frasi) > 3:
            problemi.append(f"{len(frasi)} frasi")
        if _MARKDOWN.search(r):
            problemi.append("markdown")
        if _EMOJI.search(r):
            problemi.append("emoji")
        if len(_INGLESE.findall(r)) >= 3:
            problemi.append("inglese")
    return {"ok": not problemi, "problemi": problemi}
