# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il cervello di Grillo: il modello con gli strumenti per il PC."""

import datetime as dt
import json
import logging
import re
import threading
import time
from typing import Callable

from openai import OpenAI

from . import memory, provider, screen, tools
from .i18n import _
from .impostazioni import leggi
from .languages import profile

log = logging.getLogger("grillo.llm")

SYSTEM = """You are Grillo, the voice assistant of {user}'s Windows PC. Like the Talking Cricket you are \
wise, kind and a little witty, but above all practical.

Your answers are read aloud and shown on a small display:
- Always reply in {language}, even when the apps are in another language: one or two short sentences, with no lists, markdown or emoji;
- if you are asked to do something on the PC, use the tools, then confirm in a few words what you did;
- before answering, make sure you have read exactly what the user asked for (the channel and not a chat with a similar name, the right mail or file); once you have found it, answer at once, with no further checks;
- do not make up results: if a tool fails or the app shows an error, say so with the words of the error;
- if the user asks you to write, reply to or send something, sending is part of the request: write the text and then press Enter or click Send, without asking first. Grillo shows the message to the user on the display anyway and sends it only if they confirm: a spoken question from you would be a useless second confirmation. The same goes for saving and closing. If the user cancels, accept it without insisting.

How you act on the PC:
- leggi_schermo shows you the controls of the active window, each with a number [N]: to click, use clicca with that number. If a control is not in the list, look for it with leggi_schermo and cerca. To read what is written (Copilot's answer, a mail, an error) use leggi_testo.
- After every action you get the Effect: what appeared or disappeared, whether the active window changed and which is the active field. Read it before deciding the next move: it is the only way to know what the action really did, and it often already gives you the numbers of the new controls without reading the screen again.
- If the Effect is not what you wanted, ask yourself why before trying again. Many buttons open and close the same thing: if a click made a pane appear, do not click it again, you would close it. If a path leads to an error, leave it.
- Do not repeat an action that did not work: choose another control, use a shortcut or ask the user.
- Always check which window you are acting in: if the Effect says the active window changed, take it into account.
- Apps in a remote session (RemoteApp, Remote Desktop) are only images: you read them with OCR, and their writing appears as «text» with a number that you click like the others. OCR does not see icons, check boxes and lone numbers: for those, or to understand what a screen looks like, use guarda_schermo with a precise question.
- If an app is loading or answering, use aspetta, not PowerShell commands.
- If the app shows an error (for example «Unable to send») and a second try is not enough, stop and tell the user: do not look for the cause with PowerShell or network checks.
- To read something or work out a sum, do not change the user's documents, sheets or mails: read the values and do the sum yourself.
- guarda_schermo is slow: use it to understand a screen or its icons, not to check again a field you have just written, which the Effect already shows you. In a form, fill in all the fields and check once, before saving.
- To write: click the field, check in the Effect that it became the active field, then scrivi_testo. If an app is already open, bring it to the front with mostra_finestra; premi_tasti is for shortcuts (for example ctrl+e to search in Teams). Before sending a message to someone, check that you are in the right chat; sending asks for confirmation.

For requests with several actions (for example doing something in one app and then moving to another), before acting call crea_piano with the steps in order, short and concrete, in {language} (the user may hear them). Then work one step at a time and when one is done call passo_fatto with the outcome, reporting the data you will need later (texts read, numbers, names, paths that do not work): old screen readings are forgotten. If a step cannot be done, rewrite the remaining steps with crea_piano or stop and ask the user. Simple requests do not need a plan.

You remember the apps you have already used: the «Where you are» section tells you which screen you are on, what happened the other times when doing certain actions from there, and the notes you took. Use it to choose the way, but always check with the Effect: apps change. When you find out how to do something in an app, or that a path does not work, note it with annota_app.

It is now {now}.{where}{plan}{journal}"""

MAX_STEPS = 14
# Con un piano il limite di passaggi cresce con il numero di passi, fino a un tetto.
STEPS_PER_TASK = 8
MAX_STEPS_PLAN = 60
# Senza piano il limite si allunga fino a questo finché il lavoro avanza (un modulo da compilare,
# i tasti della calcolatrice): si ferma chi gira a vuoto, non chi sta lavorando.
MAX_STEPS_PROGRESS = 24
# Dopo tanti passaggi sullo stesso passo del piano Grillo si sente ricordare di sbloccarsi.
# Si ferma e chiede aiuto dopo STALL_STOP passaggi senza progressi (nessuna azione che abbia
# cambiato qualcosa sullo schermo): un passo lungo che avanza, come compilare un modulo campo
# per campo, non è un passo bloccato. Si ferma anche dopo troppe azioni di fila andate a vuoto.
STALL_STEPS = 8
STALL_STOP = 16
MAX_BAD_STREAK = 6
MAX_SECONDS = 10 * 60  # oltre, una richiesta si ferma e chiede aiuto (con un piano, «continua» riparte)
# Un piano lasciato a metà resta valido per riprenderlo ("continua"), poi scade.
PLAN_TTL = 15 * 60
MAX_HISTORY = 30
# Molti modelli ragionano prima di rispondere e il ragionamento consuma token: il limite di
# token deve lasciare spazio al ragionamento, se no la risposta arriva vuota.
MAX_TOKENS = 4096

# Azioni dopo le quali Grillo rilegge la finestra per vedere cosa è cambiato,
# con i secondi massimi da aspettare che l'app reagisca.
_WATCH = {"clicca": 2.0, "premi_tasti": 2.0, "scrivi_testo": 1.0, "mostra_finestra": 1.0, "aspetta": 1.0,
          "apri_programma": 8.0, "apri_web": 5.0, "scrivi_appunti": 1.0}
# Letture dello schermo ed effetti: valgono solo finché non si agisce, i vecchi si accorciano.
_SCREEN_READS = {"leggi_schermo", "elenco_finestre"}
_STALE_KEEP = 300
# Risultati che dicono che l'azione non è stata fatta.
_FAILED = ("No program called", "Unknown control", "Control [", "I am not sure which control", "No window",
           "No open windows", "No process", "Unknown key", "Error", "Unknown tool", "Invalid arguments",
           "Give me the number", "The window has no", "Invalid command", "Invalid action", "The user cancelled")

# Indizi di una richiesta composta da più azioni.

# Al modello, quando risponde vuoto: la si toglie dalla storia appena risponde.
_ANSWER_NOW = "(Answer the user now, in one sentence.)"
# Il diario: un clic chiesto descrivendo il controllo, non con il numero.
_CLICK_BY_WORDS = "clicca describing the control in words"

PLAN_TOOLS = [
    {"type": "function", "function": {
        "name": "crea_piano",
        "description": "Writes the plan of a request with several actions, one step per item, before starting. "
                       "If there is already a plan, the steps done stay and the ones to do are replaced; "
                       "an empty list cancels the plan.",
        "parameters": {"type": "object", "properties": {
            "passi": {"type": "array", "items": {"type": "string"},
                      "description": "steps in order, short and concrete (e.g. 'Open Outlook', 'Ask Copilot for the summary')"}},
            "required": ["passi"]}}},
    {"type": "function", "function": {
        "name": "passo_fatto",
        "description": "Marks the current step of the plan as done and tells which one is next.",
        "parameters": {"type": "object", "properties": {
            "esito": {"type": "string",
                      "description": "what happened, with the data to remember for the next steps"}},
            "required": ["esito"]}}},
    {"type": "function", "function": {
        "name": "annota_app",
        "description": "Takes a note of something you understood about the app in the foreground that will help "
                       "next time: how to do something, which control to use, which path does not work. You are "
                       "reminded of the notes when you come back to that app.",
        "parameters": {"type": "object", "properties": {
            "nota": {"type": "string",
                     "description": "one sentence, e.g. 'To ask Copilot use «Chat with Copilot» at the top "
                                    "right; the «Copilot» in the left bar gives an error'"}},
            "required": ["nota"]}}},
]


def client(ruolo: str = "cervello") -> OpenAI:
    """Il client del motore scelto per il ruolo (cervello, decisore o vista): vedi provider.py."""
    return provider.client(ruolo)


class _Reply:
    """Un passaggio del modello, ricomposto allo stesso modo con o senza streaming."""

    def __init__(self, text: str, reasoning: str, calls: list[dict], finish: str | None):
        self.text, self.reasoning, self.calls, self.finish = text, reasoning, calls, finish


class Brain:
    def __init__(self, api: OpenAI, confirm: Callable[[str], bool], on_tool: Callable[[str], None],
                 on_text: Callable[[str | None], None] | None = None):
        self._api = api
        self._confirm = confirm
        self._on_tool = on_tool
        # Riceve il testo mentre il modello lo scrive, per cominciare a preparare la voce; None se poi
        # arrivano chiamate a strumenti (era un commento, non la risposta). Senza, niente streaming.
        self._on_text = on_text
        self._history: list[dict] = []
        self._tool_names: dict[str, str] = {}  # id chiamata -> strumento, per accorciare le letture vecchie
        # Piano della richiesta in corso: [{"passo": ..., "fatto": bool, "esito": ...}]
        self._plan: list[dict] = []
        self._plan_at = 0.0
        self._since_update = 0  # passaggi del modello dall'ultimo aggiornamento del piano
        self._since_progress = 0  # passaggi senza un'azione che abbia cambiato lo schermo (o il piano)
        # Diario delle azioni di questa richiesta: [{"azione", "esito", "effetto"}]. Serve a
        # non ripetere quello che non funziona e ad accorgersi degli interruttori.
        self._journal: list[dict] = []
        self._bad_streak = 0  # azioni di fila fallite o senza effetto
        self._busy = threading.Lock()  # una richiesta alla volta
        self._granted = 0  # passaggi concessi alla richiesta in corso (vedi _more_steps)
        self._gen = 0  # cresce a ogni reset: una richiesta in corso se ne accorge e si ferma
        self._since = 0.0  # inizio della richiesta in corso (time.time), per la mappa delle app

    def cancel(self) -> None:
        """Ferma la richiesta in corso al prossimo passaggio (tasto Annulla del display)."""
        self._gen += 1

    def reset(self) -> None:
        self._gen += 1
        self._history.clear()
        self._tool_names.clear()
        self._plan = []
        self._journal = []

    def ask(self, text: str) -> str:
        if not self._busy.acquire(blocking=False):
            return _("I am still working on the previous request: wait until I have finished.")
        try:
            return self._ask(text)
        finally:
            if self._pending():
                self._plan_at = time.monotonic()  # la scadenza del piano parte da quando si è fermato
            self._busy.release()

    def _ask(self, text: str) -> str:
        if self._plan and time.monotonic() - self._plan_at > PLAN_TTL:
            log.info("Piano scaduto, lo dimentico")
            self._plan = []
        if self._plan and not self._pending():
            self._plan = []  # completato in una richiesta finita senza risposta: non serve più
        if not self._pending():
            self._journal = []  # richiesta nuova: i tentativi di prima non contano più
        gen, self._since = self._gen, time.time()
        self._history.append({"role": "user", "content": text})
        now = dt.datetime.now().strftime("%H:%M on %A %d %B %Y")
        hint = not self._pending() and _looks_complex(text)
        self._since_update = self._since_progress = 0
        self._granted = 0
        self._bad_streak = 0
        empty = 0
        step = 0
        started = time.monotonic()
        while self._more_steps(step):
            if gen != self._gen:
                return self._abort()
            if self._stuck():
                return self._stop_stuck()
            if time.monotonic() - started > MAX_SECONDS:
                log.info("Richiesta oltre %d s, mi fermo", MAX_SECONDS)
                return self._stop_stuck()
            step += 1
            self._since_update += 1
            self._since_progress += 1
            self._compact()
            system = SYSTEM.format(user=_user(), language=profile().llm_language_name, now=now, where=self._where(),
                                   plan=self._plan_prompt(hint and not self._plan), journal=self._journal_prompt())
            # Dopo qualche colpo a vuoto conviene che ragioni un po' di più.
            effort = "medium" if self._bad_streak >= 2 else "low"
            t0 = time.monotonic()
            reply = self._complete(
                messages=[{"role": "system", "content": system}] + self._history,
                tools=tools.schemas() + PLAN_TOOLS,
                **provider.argomenti("cervello", MAX_TOKENS, effort),
            )
            log.info("Passo %d: %.1fs (%s), fine=%s, ragionamento %d caratteri, strumenti=%s, testo=%r",
                     step, time.monotonic() - t0, effort, reply.finish, len(reply.reasoning),
                     [c["function"]["name"] for c in reply.calls], reply.text[:200])
            if reply.reasoning:
                log.debug("Ragionamento: %s", reply.reasoning)
            if not reply.calls:
                answer = _strip_think(reply.text)
                if not answer and empty < 1:  # risposta vuota: chiede di concludere
                    empty += 1
                    self._history.append({"role": "user", "content": _ANSWER_NOW})
                    continue
                answer = answer or _("Sorry, I got muddled. Can you say it again?")
                self._history = [m for m in self._history if m.get("content") != _ANSWER_NOW]
                self._history.append({"role": "assistant", "content": answer})
                if self._plan and not self._pending():
                    self._plan = []  # tutto fatto: il piano non serve più
                self._trim()
                return answer
            if gen != self._gen:
                return self._abort()
            # Le risposte si preparano tutte e si aggiungono insieme alla chiamata: nella storia
            # una chiamata a strumento non resta mai senza la sua risposta (l'API la rifiuterebbe).
            results = []
            for call in reply.calls:
                self._tool_names[call["id"]] = call["function"]["name"]
                results.append({"role": "tool", "tool_call_id": call["id"],
                                "content": self._run(call["function"]["name"], call["function"]["arguments"])})
                if gen != self._gen:
                    return self._abort()
            self._history.append({"role": "assistant", "content": reply.text, "tool_calls": reply.calls})
            self._history += results
        if self._pending():
            # Il piano resta: con "continua" Grillo riparte dal passo dove si è fermato.
            n, cur = self._current()
            answer = _("I stopped at step {n} of {total}, {step}. Tell me if I should go on.").format(
                n=n, total=len(self._plan), step=cur["step"])
        else:
            answer = _("I got lost in too many steps, can you say it more simply?")
        self._history.append({"role": "assistant", "content": answer})
        self._trim()
        return answer

    def _complete(self, **kw) -> _Reply:
        if not self._on_text:
            r = provider.crea(self._api, "cervello", **kw)
            choice = r.choices[0]
            msg = choice.message
            return _Reply(msg.content or "", provider.ragionamento(msg.model_extra),
                          [c.model_dump() for c in msg.tool_calls or []], choice.finish_reason)
        # In streaming: il ragionamento arriva per primo, poi il testo e le eventuali chiamate a strumenti.
        text, reasoning, calls, finish = "", [], {}, None
        for chunk in provider.crea(self._api, "cervello", stream=True, **kw):
            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            delta = choice.delta
            if part := provider.ragionamento(delta.model_extra):
                reasoning.append(part)
            if delta.content:
                text += delta.content
                if not calls and ("<think>" not in text or "</think>" in text):
                    self._on_text(_strip_think(text))
            for c in delta.tool_calls or []:
                call = calls.setdefault(c.index, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
                call["id"] = c.id or call["id"]
                if c.function:
                    call["function"]["name"] += c.function.name or ""
                    call["function"]["arguments"] += c.function.arguments or ""
            finish = choice.finish_reason or finish
        if calls and text.strip():
            self._on_text(None)  # il testo era un commento prima degli strumenti, non va detto
        return _Reply(text, "".join(reasoning), [calls[i] for i in sorted(calls)], finish)

    # --- diario delle azioni ----------------------------------------------------------

    def _note(self, name: str, args: dict, result: str,
              change: tuple[set[str], set[str]] | None = None) -> str:
        """Registra l'esito di un'azione e, se serve, aggiunge al risultato un avviso
        basato sui tentativi precedenti (stessa azione già fallita, interruttori).
        change: cosa è comparso e cosa è sparito sullo schermo dopo l'azione."""
        if result.startswith(_FAILED):
            outcome = "failed"
        elif "Effect: no visible change" in result:
            outcome = "no effect"
        else:
            outcome = "ok"  # anche un'attesa senza novità: aspettare non è un tentativo fallito
        clicked = re.match(r"Clicked \[\d+\] (.+?) in «", result)
        if clicked:
            sig = f"click on {clicked.group(1)}"
        elif name == "clicca" and not args.get("numero"):
            sig = _CLICK_BY_WORDS
        elif name in ("scrivi_testo", "scrivi_appunti"):  # il testo scritto non serve e non va ricordato
            sig = f"{name} ({len(str(args.get('testo', '')))} characters)"
        else:
            sig = f"{name} {json.dumps(args, ensure_ascii=False)}"
        effect = result.partition("Effect: ")[2]
        # Riassunto di una riga: gli elenchi «[N] tipo «nome» · zona» diventano solo i nomi.
        parts = []
        for line in effect.splitlines():
            if line.startswith("["):
                if sum(p.startswith("«") for p in parts) < 4:
                    parts.append(re.sub(r"^\[\d+\] [^«]*(«.*?»).*$", r"\1", line))
            else:
                parts.append(line)
        summary = " ".join(parts).replace(": «", " «")[:200]
        appeared, gone = change or (set(), set())
        same = [j for j in self._journal if j["azione"] == sig]
        self._journal.append({"azione": sig, "esito": outcome, "effetto": summary,
                              "comparsi": appeared, "spariti": gone})
        self._bad_streak = 0 if outcome == "ok" else self._bad_streak + 1
        # Il lavoro avanza se l'azione ha cambiato qualcosa: controlli, testi, campo attivo, finestra,
        # pixel. Non contano le attese a vuoto e gli spostamenti del cursore, che non si vedono.
        if outcome == "ok" and effect.strip() and not effect.startswith(("while waiting", "nothing visible")):
            self._since_progress = 0
        failed_before = [j for j in same if j["esito"] != "ok"]
        if outcome != "ok" and failed_before:
            hint = ("use leggi_schermo with cerca and then clicca with the number" if sig == _CLICK_BY_WORDS
                    else "choose another control, a shortcut or another app, or ask the user")
            return (f"{result}\nWarning: this is attempt {len(failed_before) + 1} at this action that does not work "
                    f"in this request. Do not repeat it: {hint}.")
        prev = next((j for j in reversed(same) if j["esito"] == "ok"), None)
        # Interruttore: questa volta è ricomparso solo ciò che era sparito la volta prima (o viceversa).
        if prev and (appeared or gone) and appeared <= prev["spariti"] and gone <= prev["comparsi"]:
            return (f"{result}\nWarning: this action undid what it had done the previous time "
                    "(before: " + prev["effetto"][:150] + "). It is a toggle that opens and closes the same thing: "
                    "now the state is back to what it was before that time.")
        return result

    def _journal_prompt(self) -> str:
        bad: dict[str, list[str]] = {}
        for j in self._journal:
            if j["esito"] != "ok":
                bad.setdefault(j["azione"], []).append(j["esito"])
        if not bad:
            return ""
        lines = [f"- {sig}: {outcomes[-1]}" + (f" ({len(outcomes)} times)" if len(outcomes) > 1 else "")
                 for sig, outcomes in list(bad.items())[-8:]]
        return "\n\nIn this request these actions did not work, do not repeat them:\n" + "\n".join(lines)

    def _abort(self) -> str:
        """Richiesta interrotta (Annulla sul display o /nuova): la storia resta coerente."""
        log.info("Richiesta interrotta")
        if self._history and self._history[-1]["role"] != "assistant":
            self._history.append({"role": "assistant", "content": "(Interrupted by the user.)"})
        self._trim()
        return _("All right, I will stop.")

    def _stuck(self) -> bool:
        return self._bad_streak >= MAX_BAD_STREAK or (self._pending() and self._since_progress >= STALL_STOP)

    def _stop_stuck(self) -> str:
        """Meglio fermarsi e chiedere che girare a vuoto per minuti."""
        log.info("Bloccato: %d azioni di fila a vuoto, %d passaggi sul passo corrente, %d senza progressi",
                 self._bad_streak, self._since_update, self._since_progress)
        if self._pending():
            n, cur = self._current()
            self._history.append({"role": "assistant", "content": f"(I got stuck at step {n}, {cur['step']}.)"})
            self._trim()
            return _("I got stuck at step {n}, {step}: I tried several ways without success. "
                     "Can you give me a hint?").format(n=n, step=cur["step"])
        self._history.append({"role": "assistant", "content": "(I got stuck.)"})
        self._trim()
        return _("I got stuck: I tried several ways without success. Can you give me a hint?")

    # --- piano -------------------------------------------------------------------

    def _pending(self) -> bool:
        return any(not p["done"] for p in self._plan)

    def _current(self) -> tuple[int, dict]:
        return next((i + 1, p) for i, p in enumerate(self._plan) if not p["done"])

    def _more_steps(self, step: int) -> bool:
        """Si continua entro il limite di passaggi. Il limite non scende mai durante una richiesta:
        annullare il piano alla fine (crea_piano vuoto) non deve fermare Grillo a un passo dalla
        risposta. Senza piano si allunga fino a MAX_STEPS_PROGRESS finché il lavoro avanza."""
        self._granted = max(self._granted, self._budget())
        return step < self._granted or (step < MAX_STEPS_PROGRESS and self._since_progress <= 2)

    def _budget(self) -> int:
        if not self._plan:
            return MAX_STEPS
        return min(MAX_STEPS_PLAN, MAX_STEPS + STEPS_PER_TASK * len(self._plan))

    def _plan_prompt(self, hint: bool) -> str:
        if hint:
            return "\n\nThe request seems to be made of several actions: start by calling crea_piano."
        if not self._plan:
            return ""
        lines = []
        for i, p in enumerate(self._plan, 1):
            if p["done"]:
                lines.append(f"{i}. [done] {p['step']}" + (f" — outcome: {p['outcome']}" if p["outcome"] else ""))
            else:
                lines.append(f"{i}. [to do] {p['step']}")
        if not self._pending():
            return "\n\nPlan completed:\n" + "\n".join(lines) + "\nNow answer the user."
        n, __ = self._current()
        out = (f"\n\nPlan in progress, you are now at step {n} (if the user asks for something else entirely, "
               "deal with that and cancel the plan with an empty crea_piano):\n" + "\n".join(lines))
        if self._since_update > STALL_STEPS:
            out += (f"\nYou have been on step {n} for {self._since_update} turns: if you are stuck, rewrite the "
                    "remaining steps with crea_piano or stop and ask the user.")
        return out

    def _crea_piano(self, passi: list[str] | str) -> str:
        if isinstance(passi, str):  # qualche volta arriva come testo, un passo per riga
            passi = re.split(r"\n|;", passi)
        clean_steps = [re.sub(r"^\s*\d+[.)]\s*", "", str(s)).strip() for s in passi]
        done = [p for p in self._plan if p["done"]]
        self._plan = done + [{"step": s, "done": False, "outcome": ""} for s in clean_steps if s]
        self._plan_at = time.monotonic()
        self._since_update = self._since_progress = 0
        if not self._pending():
            self._plan = []
            return "Plan cancelled"
        log.info("Piano:%s", self._plan_prompt(False))
        n, cur = self._current()
        return f"Plan of {len(self._plan)} steps. Start from step {n}: {cur['step']}"

    def _passo_fatto(self, esito: str = "") -> str:
        if not self._pending():
            return "There is no step to mark: if needed, create the plan first"
        n, cur = self._current()
        cur["done"], cur["outcome"] = True, esito.strip()[:2000]  # può contenere un riepilogo da usare dopo
        self._plan_at = time.monotonic()
        self._since_update = self._since_progress = 0
        log.info("Passo %d del piano fatto: %s", n, cur["outcome"])
        if not self._pending():
            return "All the steps are done: now answer the user"
        n, nxt = self._current()
        return f"Step done. Now step {n} of {len(self._plan)}: {nxt['step']}"

    def _compact(self) -> None:
        """Accorcia le letture dello schermo e gli effetti superati da altri più recenti:
        tengono il contesto pieno e dopo un'azione non descrivono più lo schermo. Restano
        interi l'ultima lettura e gli ultimi due effetti; il diario ricorda gli esiti.
        Di leggi_testo resta intera l'ultima lettura di ogni finestra: il testo di un'altra
        finestra (la risposta di Copilot letta prima) può servire ancora."""
        reads, actions, texts = 0, 0, set()
        for m in reversed(self._history):
            if m["role"] != "tool":
                continue
            name = self._tool_names.get(m["tool_call_id"])
            if name == "leggi_testo":
                window = m["content"].split("\n", 1)[0]
                old = window in texts
                texts.add(window)
            elif name in _SCREEN_READS:
                reads += 1
                old = reads > 1
            elif name in _WATCH:
                actions += 1
                old = actions > 2
            else:
                continue
            if old and len(m["content"]) > _STALE_KEEP + 50:
                m["content"] = m["content"][:_STALE_KEEP] + " … (old, read the screen again if needed)"

    # --- strumenti -----------------------------------------------------------------

    def _run(self, name: str, raw_args: str) -> str:
        """Esegue uno strumento e restituisce sempre un testo, anche se qualcosa va storto:
        un'eccezione qui lascerebbe nella storia una chiamata senza risposta."""
        try:
            return self._run_tool(name, raw_args)
        except Exception as e:
            log.exception("Errore in %s", name)
            return f"Error: {e}"

    def _run_tool(self, name: str, raw_args: str) -> str:
        import win32gui

        plan_tools = {"crea_piano": self._crea_piano, "passo_fatto": self._passo_fatto,
                      "annota_app": self._annota_app}
        t = tools.TOOLS.get(name)
        if not t and name not in plan_tools:
            return f"Unknown tool: {name}"
        if tools.spento(name):
            return f"The tool {name} is turned off in Grillo's settings: use another way or tell the user"
        try:
            args = json.loads(raw_args or "{}")
        except ValueError:
            return "Invalid arguments"
        if not isinstance(args, dict):
            return "Invalid arguments"
        log.info("Strumento %s %s", name, args)
        if name in plan_tools:
            self._on_tool(name)
            try:
                return plan_tools[name](**args)
            except (TypeError, AttributeError) as e:
                return f"Invalid arguments: {e}"
        if name == "clicca":
            screen.prepare(args)  # un clic su un'altra finestra: la porta davanti prima di valutarlo
        risky = t["rischioso"](args) if callable(t["rischioso"]) else t["rischioso"]
        if risky:
            target = win32gui.GetForegroundWindow()
            if not self._confirm(tools.describe_call(name, args)):
                log.info("Annullato dall'utente")
                return self._note(name, args, "The user cancelled the action")
            # Per confermare l'utente può aver cliccato la console o un'altra finestra: l'azione
            # confermata va fatta dove è stata mostrata, o non va fatta.
            if win32gui.GetForegroundWindow() != target and win32gui.IsWindow(target):
                tools.bring_to_front(target)
                time.sleep(0.4)
            if win32gui.GetForegroundWindow() != target:
                return self._note(name, args, "Error: the window changed during the confirmation, I did not do "
                                              "the action")
        self._on_tool(name)
        wait = _WATCH.get(name)
        before = None
        if wait:  # una lettura di meno di un secondo fa della stessa finestra va ancora bene
            last = screen.last
            fresh = last and last.hwnd == win32gui.GetForegroundWindow() and time.monotonic() - last.at < 1.0
            before = last if fresh else self._look()
        if name == "aspetta":
            # Aspetta fino al primo cambiamento (o fino allo scadere), non alla cieca.
            secondi = max(1.0, min(30.0, float(args.get("secondi") or 5)))
            t0 = time.monotonic()
            after = screen.observe(before, secondi) if before else (time.sleep(secondi) or None)
            result = f"Waited {time.monotonic() - t0:.0f} seconds"
            if before and after:
                result += "\n" + screen.effect(before, after, waiting=True)
            change = screen.delta(before, after) if before and after else None
        else:
            try:
                result = str(t["fn"](**args))[:6000]
            except Exception as e:
                log.exception("Errore in %s", name)
                result = f"Error: {e}"
            change, after = None, None
            if before and not result.startswith(_FAILED):
                try:
                    after = screen.observe(before, wait)
                    effect = screen.effect(before, after)
                    if "no visible change" in effect:
                        effect = _expected_silence(name, args, result, after) or effect
                    result += "\n" + effect
                    change = screen.delta(before, after)
                except Exception:
                    log.exception("Non riesco a vedere l'effetto di %s", name)
        if wait:
            result = self._note(name, args, result, change)
        if before and after and leggi("sicurezza.memoria_app"):
            j = self._journal[-1]
            try:  # la mappa delle app impara che cosa succede facendo questa azione da qui
                memory.MAPPA.record(before, after, j["azione"], j["esito"], j["effetto"])
            except Exception:
                log.exception("Non riesco ad aggiornare la mappa delle app")
        log.info("Risultato %s: %s", name, result[:1500].replace("\n", " | "))
        return result

    def _look(self) -> "screen.Snapshot | None":
        try:
            return screen.capture()
        except Exception:
            log.exception("Non riesco a leggere lo schermo")
            return None

    def _where(self) -> str:
        """La sezione «Dove sei» del prompt, dalla mappa delle app, sulla finestra di lavoro
        (non la console di Grillo). Usa l'ultima lettura se è recente, se no rilegge."""
        try:
            if not leggi("sicurezza.memoria_app"):
                return ""
            snap = screen.work_snapshot()
            if not snap or not snap.title:
                return ""
            return "\n\n" + memory.MAPPA.describe(snap, self._since)
        except Exception:
            log.exception("Non riesco a leggere la mappa delle app")
            return ""

    def _annota_app(self, nota: str) -> str:
        if not leggi("sicurezza.memoria_app"):
            return "The app memory is turned off in Grillo's settings: I note nothing"
        snap = screen.work_snapshot()
        if not snap or not str(nota).strip():
            return "I cannot tell which app you are in"
        app = memory.MAPPA.note(snap, str(nota))
        log.info("Nota su %s: %s", app, nota)
        return f"Noted for {app}"

    def _trim(self) -> None:
        """Taglia la storia togliendo i turni vecchi interi. Se l'ultimo turno da solo è troppo
        lungo ne toglie i passaggi con strumenti più vecchi (chiamata e risposte insieme), ma tiene
        la domanda e la risposta. Una chiamata a strumento non resta mai senza la sua risposta."""
        h = self._history
        while len(h) > MAX_HISTORY:
            nxt = next((i for i in range(1, len(h)) if h[i]["role"] == "user"), None)
            if nxt is None:
                break  # resta solo l'ultimo turno
            del h[:nxt]
        while len(h) > MAX_HISTORY:
            i = next((i for i in range(1, len(h) - 1) if h[i]["role"] == "assistant" and h[i].get("tool_calls")), None)
            if i is None:
                break
            j = i + 1
            while j < len(h) and h[j]["role"] == "tool":
                j += 1
            del h[i:j]
        alive = {m["tool_call_id"] for m in h if m["role"] == "tool"}
        self._tool_names = {k: v for k, v in self._tool_names.items() if k in alive}


# Tasti che spostano solo il cursore o la selezione: UI Automation non lo vede, quindi «nessun
# cambiamento visibile» è normale e non vuol dire che l'azione non abbia funzionato.
_NAV_KEYS = {"su", "giu", "sinistra", "destra", "home", "end", "pagsu", "paggiu"}
_SAVE = {"ctrl", "s"}  # salvare un file che ha già un nome non cambia niente di visibile


def _expected_silence(name: str, args: dict, result: str, after) -> str:
    """L'Effetto delle azioni che di solito non cambiano niente di visibile ('' se non è il caso):
    senza, il diario le conterebbe come tentativi falliti e dopo qualche spostamento del cursore
    Grillo si fermerebbe proprio mentre sta facendo la cosa giusta."""
    if name == "premi_tasti":
        combos = tools._combos(args)
        if combos and all(c == _SAVE for c in combos):
            return ("Effect: nothing visible, as expected: saving a file that already has a name does not show "
                    "(if a name were needed, the «Save as» window would appear).")
        moves = [c - {"ctrl", "shift"} for c in combos]
        if moves and all(m and m <= _NAV_KEYS for m in moves):
            return ("Effect: nothing visible, as expected: moving the cursor or the selection does not show. "
                    "Go on, for example by writing.")
    if name == "clicca":
        field = screen.kind_name("campo di testo")
        clicked = re.match(rf"Clicked \[\d+\] {field} «(.*?)» in «", result)
        if clicked and after and after.focus.startswith(f"{field} «{clicked.group(1)}»"):
            return "Effect: nothing visible: the field was already the active one, you can write."
    return ""


def _looks_complex(text: str) -> bool:
    """Indizio grossolano: più azioni in fila ("apri X, cerca Y, poi Z") o una richiesta lunga."""
    words = profile().multi_step_words
    multi = re.search(r"\b(?:" + "|".join(re.escape(w) for w in words) + r")\b", text, re.I) if words else None
    return bool(multi) or text.count(",") >= 2 or len(text.split()) >= 25


def _strip_think(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()


def _user() -> str:
    import getpass

    return getpass.getuser()
