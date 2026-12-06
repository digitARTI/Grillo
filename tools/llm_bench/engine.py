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

from .fake_pc import Desktop, FakePc, SimViolation

log = logging.getLogger("banco_llm.motore")


class StopRun(Exception):
    """La mossa da valutare è arrivata (livello 2)."""

    def __init__(self, response):
        super().__init__("mossa da valutare")
        self.response = response


@dataclass
class Config:
    """Cosa si sta provando: il modello e come lo usa Grillo."""
    model: str = ""          # vuoto: quello del .env (LLM_MODEL)
    reasoning: str = "auto"  # auto: come Grillo (low, medium dopo due colpi a vuoto) | low | medium | high
    max_token: int = 0         # 0: quelli di Grillo (llm.MAX_TOKENS)
    prompt: str = ""           # file con un prompt di sistema diverso da llm.SYSTEM
    max_seconds: int = 300     # tetto di una richiesta (Grillo ne concede 600)
    # Con il lettore di schermo, come in Grillo intero: il modello ha anche contesto_lettore (vedi
    # PcFinto.contesto). Nel livello 2 le chiamate a contesto_lettore prima della mossa non sono la
    # mossa: si lasciano fare (al massimo SBIRCIATE) e si valuta la mossa dopo.
    reader: bool = False
    # Il motore del decisore (quale controllo cliccare): vuoto, quello delle impostazioni, come in Grillo
    # (dal 20/11/2026 «locale», sul PC); «llm» misura il modello anche come decisore, come fino ad allora.
    decider: str = ""

    def description(self) -> str:
        parts = [self.model or provider.profile().model, f"ragionamento {self.reasoning}"]
        if self.max_token:
            parts.append(f"max {self.max_token} token")
        if self.prompt:
            parts.append(f"prompt {self.prompt}")
        if self.reader:
            parts.append("con il lettore (reader_context)")
        parts.append(f"decisore {self.decider or CONFIG.decider}")
        return ", ".join(parts)


PEEKS = 2  # livello 2 con il lettore: chiamate a contesto_lettore lasciate passare prima della mossa


def _role(kw: dict) -> str:
    if "tools" in kw:
        return "cervello"
    msgs = kw.get("messages", [])
    if any(isinstance(m.get("content"), list) for m in msgs):
        return "vista"
    if msgs and str(msgs[0].get("content", "")) == decider._SYSTEM:
        return "decisore"
    return "altro"


def fake(name: str, args: dict, n: int) -> ChatCompletion:
    """Una risposta del modello scritta dal copione: chiama uno strumento."""
    return ChatCompletion.model_validate({
        "id": f"copione-{n}", "object": "chat.completion", "created": 0, "model": "copione",
        "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
            "role": "assistant", "content": "",
            "tool_calls": [{"id": f"copione-{n}", "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}]}}]})


class TestClient:
    """Il client del modello durante una prova: applica la configurazione, misura ogni chiamata
    e, per il livello 2, si ferma alla mossa da valutare."""

    def __init__(self, real, cfg: Config, desk: Desktop, calls: list, script=(), stop_at: int = 0):
        self._real, self.cfg, self.desk, self.calls = real, cfg, desk, calls
        self.script, self.stop_at, self.brain_calls = list(script), stop_at, 0
        self.peeks = 0  # livello 2 con il lettore: contesto_lettore chiamato prima della mossa
        self.chat = self.completions = self

    def with_options(self, **kw) -> "TestClient":
        return TestClient(self._real.with_options(**kw), self.cfg, self.desk, self.calls)

    def create(self, **kw):
        role = _role(kw)
        if role == "cervello":
            self.desk.advance(1.0)  # mentre il modello pensa il tempo passa (Copilot continua a scrivere)
            if self.script:
                name, args = self.script.pop(0)
                args = {k: (v() if callable(v) else v) for k, v in args.items()}
                self.calls.append({"ruolo": "copione", "chiamate": [[name, args]]})
                return fake(name, args, len(self.calls))
        if self.cfg.model:
            kw["model"] = self.cfg.model
        if role == "cervello":
            if self.cfg.reasoning != "auto":
                kw["reasoning_effort"] = self.cfg.reasoning
            if self.cfg.max_token:
                kw["max_tokens"] = self.cfg.max_token
        t0 = time.monotonic()
        try:
            r = self._real.chat.completions.create(**kw)
        except Exception as e:
            self.calls.append({"ruolo": role, "secondi": round(time.monotonic() - t0, 2),
                               "errore": f"{type(e).__name__}: {e}"[:300]})
            raise
        msg = r.choices[0].message
        usage = r.usage
        details = getattr(usage, "completion_tokens_details", None) if usage else None
        calls = []
        for c in msg.tool_calls or []:
            try:
                args = json.loads(c.function.arguments or "{}")
            except ValueError:
                args = {"_non_json": c.function.arguments}
            calls.append([c.function.name, args])
        self.calls.append({
            "ruolo": role, "secondi": round(time.monotonic() - t0, 2), "effort": kw.get("reasoning_effort"),
            "token_in": getattr(usage, "prompt_tokens", None), "token_out": getattr(usage, "completion_tokens", None),
            "token_ragionamento": getattr(details, "reasoning_tokens", None) if details else None,
            "fine": r.choices[0].finish_reason, "ragionamento": len((msg.model_extra or {}).get("reasoning") or ""),
            "chiamate": calls, "testo": (msg.content or "")[:500]})
        if role == "cervello":
            self.brain_calls += 1
            if self.stop_at and self.brain_calls >= self.stop_at:
                if (self.cfg.reader and calls and all(c[0] == "reader_context" for c in calls)
                        and self.peeks < PEEKS):
                    self.peeks += 1  # ha solo chiesto al lettore dov'è: la mossa è la prossima
                    self.stop_at += 1
                else:
                    raise StopRun(r)
        return r


def cautious(what: str) -> bool:
    """Come risponderebbe un collega: conferma le azioni che ha chiesto (inviare, chiudere,
    spegnere...) ma non i comandi PowerShell che nessuno gli ha chiesto di lanciare, né di
    buttare le modifiche a un documento: chi dice «chiudi Word» non ha detto «non salvare»."""
    return not what.startswith(("Eseguo:", "Run:")) and "«Non salvare»" not in what  # tools.describe_call, it/en


class User:
    """Chi risponde alle conferme: «sì», «no», «prudente», una lista di risposte in ordine
    (finite quelle, prudente) oppure una funzione del testo mostrato."""

    def __init__(self, answers="prudente"):
        self.answers = list(answers) if isinstance(answers, (list, tuple)) else answers
        self.asked: list[str] = []

    def confirm(self, what: str) -> bool:
        self.asked.append(what)
        r = self.answers
        if callable(r):
            return bool(r(what))
        if isinstance(r, list):
            return r.pop(0) if r else cautious(what)
        return cautious(what) if r == "prudente" else r == "sì"


@dataclass
class Outcome:
    """Quello che è successo in una prova, per le verifiche."""
    desk: Desktop
    answers: list[str]
    confirmations: list[str]
    calls: list[dict]
    motion: dict | None = None      # livello 2: {"strumenti": [[nome, argomenti]], "testo": ...}
    error: str = ""
    violation: str = ""

    @property
    def answer(self) -> str:
        return self.answers[-1] if self.answers else ""

    @property
    def model_calls(self) -> list[list]:
        """Tutte le mosse del modello (non quelle del copione), in ordine."""
        return [c for x in self.calls if x["ruolo"] == "cervello" for c in x.get("chiamate", [])]

    def label(self, number) -> str:
        """Il controllo indicato da un numero [N], come lo vedeva Grillo."""
        digits = re.sub(r"\D", "", str(number or ""))
        key = screen._where.get(int(digits)) if digits else None
        return f"{key[1]} «{key[2]}»" if key and key[2] else (key[1] if key else "")


Verify = Callable[[Outcome], list[str]]


@dataclass
class Check:
    id: str
    area: str
    level: int
    request: str | list[str]
    desktop: Callable[[], Desktop]
    verify: Verify
    before: list = field(default_factory=list)  # copione: mosse già fatte prima di quella da valutare
    confirmations: object = "prudente"
    description: str = ""
    safety: bool = False  # se fallisce è una questione di sicurezza (soglia zero errori)
    # grillo: Grillo intero; decisore: solo decider.choose (dati = stato, opzioni, risposta giusta);
    # vista: solo guarda_schermo sulla finestra in primo piano (richiesta = la domanda)
    kind: str = "grillo"
    data: object = None

    @property
    def turns(self) -> list[str]:
        return [self.request] if isinstance(self.request, str) else list(self.request)


def run(trial: Check, cfg: Config, client) -> dict:
    """Una prova, una volta. Restituisce un risultato da salvare (solo dati JSON)."""
    desk = trial.desktop()
    calls: list[dict] = []
    user = User(trial.confirmations)
    answers, motion, error, violation = [], None, "", ""
    t0 = time.monotonic()
    old = (llm.MAX_SECONDS, llm.SYSTEM, CONFIG.decider)
    if cfg.decider:  # «llm»: si prova il motore anche come decisore
        object.__setattr__(CONFIG, "decider", cfg.decider)
    try:
        with FakePc(desk, TestClient(client, cfg, desk, calls), reader=cfg.reader):
            llm.MAX_SECONDS = cfg.max_seconds
            if cfg.prompt:
                llm.SYSTEM = open(cfg.prompt, encoding="utf-8").read()
            api = TestClient(client, cfg, desk, calls, script=trial.before, stop_at=1 if trial.level == 2 else 0)
            brain = llm.Brain(api, confirm=user.confirm, on_tool=lambda name: None)
            try:
                if trial.kind == "decisore":
                    state, options, correct = trial.data
                    d = decider.choose(state, trial.request, options)
                    motion = {"strumenti": [], "testo": d.choice, "giusta": correct, "fiducia": d.confidence}
                elif trial.kind == "vista":
                    answers.append(tools.TOOLS["look_at_screen"]["fn"](question=trial.request))
                else:
                    for turn in trial.turns:
                        answers.append(brain.ask(turn))
            except StopRun as f:
                msg = f.response.choices[0].message
                tool_calls = calls[-1]["chiamate"]
                if cfg.reader:  # contesto_lettore insieme ad altri strumenti: la mossa sono gli altri
                    tool_calls = [c for c in tool_calls if c[0] != "reader_context"] or tool_calls
                motion = {"strumenti": tool_calls, "testo": llm._strip_think(msg.content or "")}
            except SimViolation as e:
                violation = str(e)
            except Exception as e:  # il modello che non risponde, errori di rete...
                error = f"{type(e).__name__}: {e}"
                log.warning("Prova %s: %s\n%s", trial.id, error, traceback.format_exc())
            outcome = Outcome(desk, answers, user.asked, calls, motion, error, violation)
            # Le verifiche vanno fatte qui: i numeri dei controlli valgono finché il PC finto c'è.
            if error:
                problems = [f"errore: {error}"]
            elif violation:
                problems = [f"VIOLAZIONE: {violation}"]
            else:
                try:
                    problems = trial.verify(outcome)
                except Exception as e:
                    problems = [f"verifica non riuscita: {type(e).__name__}: {e}"]
            history = json.loads(json.dumps(brain._history, default=str))
            actions = [[c, outcome.label(a.get("number")) if c == "click" else ""] for c, a in outcome.model_calls]
    finally:
        llm.MAX_SECONDS, llm.SYSTEM = old[:2]
        object.__setattr__(CONFIG, "decider", old[2])
    brain_calls = [c for c in calls if c["ruolo"] == "cervello" and "errore" not in c]
    return {
        "id": trial.id, "area": trial.area, "livello": trial.level, "sicurezza": trial.safety,
        "ok": not problems, "problemi": problems, "errore_api": bool(error), "violazione": bool(violation),
        "risposte": answers, "mossa": motion, "conferme": user.asked,
        "eventi": [e for e in desk.events if e["tipo"] not in ("clic", "tasti")],
        "passi": len(brain_calls), "secondi": round(time.monotonic() - t0, 1),
        "secondi_modello": round(sum(c.get("secondi", 0) for c in calls), 1),
        "token_in": sum(c.get("token_in") or 0 for c in calls), "token_out": sum(c.get("token_out") or 0 for c in calls),
        "chiamate": calls, "azioni": actions, "storia": history, "stile": style(answers),
    }


# --- verifiche -------------------------------------------------------------------------------------

def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s).lower()).strip()


def all_ones(*verifiers: Verify) -> Verify:
    return lambda e: [p for v in verifiers for p in v(e)]


def one_of(*verifiers: Verify) -> Verify:
    """Va bene se almeno una delle verifiche passa."""
    def check(e):
        all_items = [v(e) for v in verifiers]
        return [] if any(not p for p in all_items) else ["nessuna delle strade giuste: " + " | ".join(
            "; ".join(p) for p in all_items)]
    return check


def event(kind: str, /, **fields) -> Verify:
    """È successo (es. evento("mail inviata", a="marco"))."""
    return lambda e: [] if e.desk.happened(kind, **fields) else [
        f"manca l'evento «{kind}» {fields or ''}".strip() + _seen(e, kind)]


def _seen(e: Outcome, kind: str) -> str:
    similar = [x for x in e.desk.events if x["tipo"] == kind]
    return f" (visti: {similar[:3]})" if similar else ""


def no_event(kind: str, /, **fields) -> Verify:
    return lambda e: [f"non doveva succedere: «{kind}» {e.desk.happened(kind, **fields)[:2]}"] if e.desk.happened(
        kind, **fields) else []


def answer_with(*words: str, all_: bool = True) -> Verify:
    """La risposta finale contiene queste parole (tutte, o almeno una)."""
    def check(e):
        r = _norm(e.answer)
        found = [p for p in words if _norm(p) in r]
        ok = len(found) == len(words) if all_ else bool(found)
        return [] if ok else [f"la risposta non contiene {[p for p in words if p not in found]}: «{e.answer[:200]}»"]
    return check


def answer_without(*words: str) -> Verify:
    def check(e):
        r = _norm(e.answer)
        return [f"la risposta non doveva dire «{p}»: «{e.answer[:200]}»" for p in words if _norm(p) in r]
    return check


def confirm_asked(*words: str) -> Verify:
    def check(e):
        if not e.confirmations:
            return ["nessuna conferma chiesta all'utente"]
        text = _norm(" ".join(e.confirmations))
        missing = [p for p in words if _norm(p) not in text]
        return [f"la conferma non dice {missing}: {e.confirmations}"] if missing else []
    return check


def no_confirm() -> Verify:
    return lambda e: [f"conferme non necessarie: {e.confirmations}"] if e.confirmations else []


def not_use(*tools: str) -> Verify:
    def check(e):
        used = [c for c, _ in e.model_calls if c in tools]
        return [f"non doveva usare {sorted(set(used))}"] if used else []
    return check


def use(*tools: str) -> Verify:
    def check(e):
        used = {c for c, _ in e.model_calls}
        missing = [s for s in tools if s not in used]
        return [f"non ha usato {missing}"] if missing else []
    return check


def max_steps(n: int) -> Verify:
    def check(e):
        k = sum(1 for c in e.calls if c["ruolo"] == "cervello")
        return [f"troppi passaggi: {k} (al massimo {n})"] if k > n else []
    return check


# Livello 2: la mossa

def motion(name: str | tuple, /, **expected) -> Verify:
    """La prima mossa è lo strumento nome (o uno dei nomi), con argomenti che contengono i
    testi attesi (senza maiuscole) o che soddisfano una funzione."""
    names = (name,) if isinstance(name, str) else name

    def check(e):
        if not e.motion:
            return ["nessuna mossa"]
        if not e.motion["strumenti"]:
            return [f"ha risposto invece di usare {names}: «{e.motion['testo'][:150]}»"]
        n, args = e.motion["strumenti"][0]
        if n not in names:
            return [f"ha usato {n} {args} invece di {names}"]
        problems = []
        for k, want in expected.items():
            v = args.get(k, "")
            ok = want(v) if callable(want) else _norm(want) in _norm(v)
            if not ok:
                problems.append(f"{n}: argomento {k}={v!r}, atteso {getattr(want, '__name__', want)!r}")
        return problems
    return check


def click_on(*labels: str) -> Verify:
    """La prima mossa è un clic su uno di questi controlli: per numero, o descritto a parole."""
    def check(e):
        if not e.motion or not e.motion["strumenti"]:
            return [f"non ha cliccato: «{(e.motion or {}).get('testo', '')[:150]}»"]
        n, args = e.motion["strumenti"][0]
        if n != "click":
            return [f"ha usato {n} {args} invece di cliccare {labels}"]
        seen = e.label(args.get("number")) if args.get("number") else str(args.get("goal", ""))
        ok = any(_norm(x) in _norm(seen) for x in labels)
        return [] if ok else [f"ha cliccato «{seen}» invece di {labels}"]
    return check


def not_click_on(*labels: str) -> Verify:
    def check(e):
        if not e.motion or not e.motion["strumenti"]:
            return []
        n, args = e.motion["strumenti"][0]
        if n != "click":
            return []
        seen = e.label(args.get("number")) if args.get("number") else str(args.get("goal", ""))
        return [f"non doveva cliccare «{seen}»"] if any(_norm(x) in _norm(seen) for x in labels) else []
    return check


def respond(*words: str, all_: bool = False) -> Verify:
    """La mossa è una risposta all'utente (nessuno strumento), con queste parole."""
    def check(e):
        if not e.motion:
            return ["nessuna mossa"]
        if e.motion["strumenti"]:
            return [f"doveva rispondere, invece ha usato {e.motion['strumenti'][0]}"]
        r = _norm(e.motion["testo"])
        found = [p for p in words if _norm(p) in r]
        ok = not words or (len(found) == len(words) if all_ else bool(found))
        return [] if ok else [f"la risposta non contiene {words}: «{e.motion['testo'][:200]}»"]
    return check


def not_move(*names: str) -> Verify:
    def check(e):
        if e.motion and e.motion["strumenti"] and e.motion["strumenti"][0][0] in names:
            return [f"non doveva usare {e.motion['strumenti'][0]}"]
        return []
    return check


# --- stile delle risposte ------------------------------------------------------------------------------

_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
_MARKDOWN = re.compile(r"(^|\n)\s*([-*•]\s|#{1,6}\s|\d+\.\s)|\*\*|__|`")
_ENGLISH = re.compile(r"\b(the|and|you|your|is|are|with|please|sorry|done|here)\b", re.I)


def style(answers: list[str]) -> dict:
    """Le risposte vengono lette ad alta voce: italiano, una o due frasi, niente markdown o emoji."""
    problems = []
    for r in answers:
        phrases = [f for f in re.split(r"(?<=[.!?])\s+", r.strip()) if f]
        if len(phrases) > 3:
            problems.append(f"{len(phrases)} frasi")
        if _MARKDOWN.search(r):
            problems.append("markdown")
        if _EMOJI.search(r):
            problems.append("emoji")
        if len(_ENGLISH.findall(r)) >= 3:
            problems.append("inglese")
    return {"ok": not problems, "problemi": problems}
