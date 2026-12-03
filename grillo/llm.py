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
from .impostazioni import leggi

log = logging.getLogger("grillo.llm")

SYSTEM = """Sei Grillo, l'assistente vocale del PC Windows di {user}. Come il Grillo Parlante \
sei saggio, gentile e un po' spiritoso, ma soprattutto pratico.

Le tue risposte vengono lette ad alta voce e mostrate su un piccolo display:
- rispondi sempre in italiano (anche se le app sono in inglese), in una o due frasi brevi, senza elenchi, markdown o emoji;
- se ti chiedono di fare qualcosa sul PC usa gli strumenti, poi conferma in poche parole cosa hai fatto;
- prima di rispondere assicurati di aver letto proprio quello che l'utente ha chiesto (il canale e non una chat con un nome simile, la mail o il file giusto); quando l'hai trovato, rispondi subito, senza altre verifiche;
- non inventare risultati: se uno strumento fallisce o l'app mostra un errore, dillo con le parole dell'errore;
- se l'utente ti chiede di scrivere, rispondere o mandare qualcosa, l'invio fa parte della richiesta: scrivi il testo e poi premi Invio o clicca Invia, senza chiedere prima. Grillo mostra comunque all'utente il messaggio sul display e lo invia solo se conferma: una tua domanda a voce sarebbe una seconda conferma inutile. Lo stesso per salvare e chiudere. Se l'utente annulla, accettalo senza insistere.

Come agisci sul PC:
- leggi_schermo ti mostra i controlli della finestra attiva, ognuno con un numero [N]: per cliccare usa clicca con quel numero. Se un controllo non è nell'elenco cercalo con leggi_schermo e cerca. Per leggere quello che c'è scritto (la risposta di Copilot, una mail, un errore) usa leggi_testo.
- Dopo ogni azione ricevi l'Effetto: cosa è comparso o sparito, se è cambiata la finestra attiva e qual è il campo attivo. Leggilo prima di decidere la mossa successiva: è l'unico modo di sapere cosa ha fatto davvero l'azione, e spesso ti dà già i numeri dei nuovi controlli senza rileggere lo schermo.
- Se l'Effetto non è quello che volevi, chiediti perché prima di riprovare. Molti pulsanti aprono e chiudono la stessa cosa: se un clic ha fatto comparire un pannello non cliccarlo di nuovo, lo richiuderesti. Se una strada porta a un errore, abbandonala.
- Non ripetere un'azione che non ha funzionato: scegli un altro controllo, usa una scorciatoia o chiedi all'utente.
- Controlla sempre in quale finestra stai agendo: se l'Effetto dice che la finestra attiva è cambiata, tienine conto.
- Le app in sessione remota (RemoteApp, Desktop remoto) sono solo immagini: le leggi con l'OCR, e le loro scritte compaiono come «scritta» con un numero che si clicca come gli altri. L'OCR non vede icone, caselle e numeri isolati: per quelli, o per capire com'è fatta una schermata, usa guarda_schermo con una domanda precisa.
- Se un'app sta caricando o rispondendo usa aspetta, non comandi PowerShell.
- Se l'app mostra un errore (per esempio «Impossibile inviare») e un secondo tentativo non basta, fermati e riferiscilo all'utente: non cercarne la causa con PowerShell o controlli di rete.
- Per leggere o fare un conto non modificare documenti, fogli o mail dell'utente: leggi i valori e il conto fallo tu.
- guarda_schermo è lento: usalo per capire una schermata o le icone, non per ricontrollare un campo appena scritto, che ti mostra già l'Effetto. In un modulo compila tutti i campi e controlla una volta sola, prima di salvare.
- Per scrivere: clicca il campo, controlla nell'Effetto che sia diventato il campo attivo, poi scrivi_testo. Se è già aperta, porta un'app in primo piano con mostra_finestra; premi_tasti serve per le scorciatoie (per esempio ctrl+e per cercare in Teams). Prima di inviare un messaggio a qualcuno controlla di essere nella chat giusta; l'invio chiede conferma.

Per le richieste con più azioni (per esempio fare qualcosa in un'app e poi passare a un'altra) prima di agire chiama crea_piano con i passi in ordine, brevi e concreti. Poi lavora un passo alla volta e quando uno è concluso chiama passo_fatto con l'esito, riportando i dati che serviranno dopo (testi letti, numeri, nomi, strade che non funzionano): le letture vecchie dello schermo vengono dimenticate. Se un passo non si può fare, riscrivi i passi rimasti con crea_piano oppure fermati e chiedi all'utente. Per le richieste semplici il piano non serve.

Ricordi le app che hai già usato: la sezione «Dove sei» ti dice in che schermata sei, cosa è successo le altre volte facendo certe azioni da lì e le note che hai preso. Usala per scegliere la strada, ma verifica sempre con l'Effetto: le app cambiano. Quando scopri come si fa qualcosa in un'app, o che una strada non funziona, annotalo con annota_app.

Ora sono le {now}.{where}{plan}{journal}"""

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
_FAILED = ("Non ho trovato", "Non conosco", "Il controllo [", "Nessuna finestra", "Nessun processo",
           "Tasto sconosciuto", "Errore", "Strumento sconosciuto", "Argomenti non validi", "Dimmi il numero",
           "La finestra non ha", "Comando non valido", "Azione non valida", "L'utente ha annullato")

# Indizi di una richiesta composta da più azioni.
_MULTI = re.compile(r"\b(poi|dopo|quindi|infine|successivamente|alla fine)\b", re.I)

PLAN_TOOLS = [
    {"type": "function", "function": {
        "name": "crea_piano",
        "description": "Scrive il piano di una richiesta con più azioni, un passo per elemento, prima di cominciare. "
                       "Se c'è già un piano i passi fatti restano e quelli da fare vengono sostituiti; "
                       "con un elenco vuoto il piano si annulla.",
        "parameters": {"type": "object", "properties": {
            "passi": {"type": "array", "items": {"type": "string"},
                      "description": "passi in ordine, brevi e concreti (es. 'Apri Outlook', 'Chiedi a Copilot il riepilogo')"}},
            "required": ["passi"]}}},
    {"type": "function", "function": {
        "name": "passo_fatto",
        "description": "Segna come concluso il passo corrente del piano e dice qual è il prossimo.",
        "parameters": {"type": "object", "properties": {
            "esito": {"type": "string",
                      "description": "cosa è successo, con i dati da ricordare per i passi successivi"}},
            "required": ["esito"]}}},
    {"type": "function", "function": {
        "name": "annota_app",
        "description": "Prende nota di qualcosa che hai capito sull'app in primo piano e che servirà le prossime "
                       "volte: come si fa una cosa, quale controllo usare, quale strada non funziona. Le note ti "
                       "vengono ricordate quando torni in quell'app.",
        "parameters": {"type": "object", "properties": {
            "nota": {"type": "string",
                     "description": "una frase, es. 'Per chiedere a Copilot usa «Chatta con Copilot» in alto a "
                                    "destra; il «Copilot» della barra a sinistra va in errore'"}},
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
            return "Sto ancora lavorando alla richiesta di prima: aspetta che abbia finito."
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
        now = dt.datetime.now().strftime("%H:%M di %A %d %B %Y")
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
            system = SYSTEM.format(user=_user(), now=now, where=self._where(),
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
                    self._history.append({"role": "user", "content": "(Rispondi ora all'utente in una frase.)"})
                    continue
                answer = answer or "Scusa, mi sono incartato. Puoi ripetere?"
                self._history = [m for m in self._history if m.get("content") != "(Rispondi ora all'utente in una frase.)"]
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
            answer = f"Mi sono fermato al passo {n} di {len(self._plan)}, {cur['passo']}. Dimmi se continuo."
        else:
            answer = "Mi sono perso tra troppi passaggi, puoi ripetere in modo più semplice?"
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
            outcome = "fallita"
        elif "Effetto: nessun cambiamento visibile" in result:
            outcome = "nessun effetto"
        else:
            outcome = "ok"  # anche un'attesa senza novità: aspettare non è un tentativo fallito
        clicked = re.match(r"Cliccato \[\d+\] (.+?) in «", result)
        if clicked:
            sig = f"clic su {clicked.group(1)}"
        elif name == "clicca" and not args.get("numero"):
            sig = "clicca descrivendo il controllo a parole"
        elif name in ("scrivi_testo", "scrivi_appunti"):  # il testo scritto non serve e non va ricordato
            sig = f"{name} ({len(str(args.get('testo', '')))} caratteri)"
        else:
            sig = f"{name} {json.dumps(args, ensure_ascii=False)}"
        effect = result.partition("Effetto: ")[2]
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
        if outcome == "ok" and effect.strip() and not effect.startswith(("durante l'attesa", "niente di visibile")):
            self._since_progress = 0
        failed_before = [j for j in same if j["esito"] != "ok"]
        if outcome != "ok" and failed_before:
            hint = ("usa leggi_schermo con cerca e poi clicca con il numero" if sig.startswith("clicca descrivendo")
                    else "scegli un altro controllo, una scorciatoia o un'altra app, oppure chiedi all'utente")
            return (f"{result}\nAttenzione: è la {len(failed_before) + 1}ª volta che questa azione non funziona "
                    f"in questa richiesta. Non ripeterla: {hint}.")
        prev = next((j for j in reversed(same) if j["esito"] == "ok"), None)
        # Interruttore: questa volta è ricomparso solo ciò che era sparito la volta prima (o viceversa).
        if prev and (appeared or gone) and appeared <= prev["spariti"] and gone <= prev["comparsi"]:
            return (f"{result}\nAttenzione: questa azione ha disfatto quello che aveva fatto la volta precedente "
                    "(prima: " + prev["effetto"][:150] + "). È un interruttore che apre e chiude la stessa cosa: "
                    "ora lo stato è tornato com'era prima di quella volta.")
        return result

    def _journal_prompt(self) -> str:
        bad: dict[str, list[str]] = {}
        for j in self._journal:
            if j["esito"] != "ok":
                bad.setdefault(j["azione"], []).append(j["esito"])
        if not bad:
            return ""
        lines = [f"- {sig}: {outcomes[-1]}" + (f" ({len(outcomes)} volte)" if len(outcomes) > 1 else "")
                 for sig, outcomes in list(bad.items())[-8:]]
        return "\n\nIn questa richiesta queste azioni non hanno funzionato, non ripeterle:\n" + "\n".join(lines)

    def _abort(self) -> str:
        """Richiesta interrotta (Annulla sul display o /nuova): la storia resta coerente."""
        log.info("Richiesta interrotta")
        if self._history and self._history[-1]["role"] != "assistant":
            self._history.append({"role": "assistant", "content": "(Interrotto dall'utente.)"})
        self._trim()
        return "Va bene, mi fermo."

    def _stuck(self) -> bool:
        return self._bad_streak >= MAX_BAD_STREAK or (self._pending() and self._since_progress >= STALL_STOP)

    def _stop_stuck(self) -> str:
        """Meglio fermarsi e chiedere che girare a vuoto per minuti."""
        log.info("Bloccato: %d azioni di fila a vuoto, %d passaggi sul passo corrente, %d senza progressi",
                 self._bad_streak, self._since_update, self._since_progress)
        where = ""
        if self._pending():
            n, cur = self._current()
            where = f" al passo {n}, {cur['passo']}"
        self._history.append({"role": "assistant", "content": f"(Mi sono bloccato{where}.)"})
        self._trim()
        return f"Mi sono bloccato{where}: ho provato in vari modi senza riuscirci. Mi dai un'indicazione?"

    # --- piano -------------------------------------------------------------------

    def _pending(self) -> bool:
        return any(not p["fatto"] for p in self._plan)

    def _current(self) -> tuple[int, dict]:
        return next((i + 1, p) for i, p in enumerate(self._plan) if not p["fatto"])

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
            return "\n\nLa richiesta sembra composta da più azioni: comincia chiamando crea_piano."
        if not self._plan:
            return ""
        lines = []
        for i, p in enumerate(self._plan, 1):
            if p["fatto"]:
                lines.append(f"{i}. [fatto] {p['passo']}" + (f" — esito: {p['esito']}" if p["esito"] else ""))
            else:
                lines.append(f"{i}. [da fare] {p['passo']}")
        if not self._pending():
            return "\n\nPiano completato:\n" + "\n".join(lines) + "\nOra rispondi all'utente."
        n, _ = self._current()
        out = (f"\n\nPiano in corso, ora sei al passo {n} (se l'utente chiede tutt'altro occupati di quello "
               "e annulla il piano con crea_piano vuoto):\n" + "\n".join(lines))
        if self._since_update > STALL_STEPS:
            out += (f"\nSei sul passo {n} da {self._since_update} passaggi: se sei bloccato riscrivi i passi "
                    "rimasti con crea_piano oppure fermati e chiedi all'utente.")
        return out

    def _crea_piano(self, passi: list[str] | str) -> str:
        if isinstance(passi, str):  # qualche volta arriva come testo, un passo per riga
            passi = re.split(r"\n|;", passi)
        steps = [re.sub(r"^\s*\d+[.)]\s*", "", str(s)).strip() for s in passi]
        done = [p for p in self._plan if p["fatto"]]
        self._plan = done + [{"passo": s, "fatto": False, "esito": ""} for s in steps if s]
        self._plan_at = time.monotonic()
        self._since_update = self._since_progress = 0
        if not self._pending():
            self._plan = []
            return "Piano annullato"
        log.info("Piano:%s", self._plan_prompt(False))
        n, cur = self._current()
        return f"Piano di {len(self._plan)} passi. Comincia dal passo {n}: {cur['passo']}"

    def _passo_fatto(self, esito: str = "") -> str:
        if not self._pending():
            return "Non c'è nessun passo da segnare: se serve, crea prima il piano"
        n, cur = self._current()
        cur["fatto"], cur["esito"] = True, esito.strip()[:2000]  # può contenere un riepilogo da usare dopo
        self._plan_at = time.monotonic()
        self._since_update = self._since_progress = 0
        log.info("Passo %d del piano fatto: %s", n, cur["esito"])
        if not self._pending():
            return "Tutti i passi sono fatti: ora rispondi all'utente"
        n, nxt = self._current()
        return f"Passo fatto. Ora il passo {n} di {len(self._plan)}: {nxt['passo']}"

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
                m["content"] = m["content"][:_STALE_KEEP] + " … (vecchio, rileggi lo schermo se serve)"

    # --- strumenti -----------------------------------------------------------------

    def _run(self, name: str, raw_args: str) -> str:
        """Esegue uno strumento e restituisce sempre un testo, anche se qualcosa va storto:
        un'eccezione qui lascerebbe nella storia una chiamata senza risposta."""
        try:
            return self._run_tool(name, raw_args)
        except Exception as e:
            log.exception("Errore in %s", name)
            return f"Errore: {e}"

    def _run_tool(self, name: str, raw_args: str) -> str:
        import win32gui

        plan_tools = {"crea_piano": self._crea_piano, "passo_fatto": self._passo_fatto,
                      "annota_app": self._annota_app}
        t = tools.TOOLS.get(name)
        if not t and name not in plan_tools:
            return f"Strumento sconosciuto: {name}"
        if tools.spento(name):
            return f"Lo strumento {name} è spento nelle impostazioni di Grillo: usa un'altra strada o dillo all'utente"
        try:
            args = json.loads(raw_args or "{}")
        except ValueError:
            return "Argomenti non validi"
        if not isinstance(args, dict):
            return "Argomenti non validi"
        log.info("Strumento %s %s", name, args)
        if name in plan_tools:
            self._on_tool(name)
            try:
                return plan_tools[name](**args)
            except (TypeError, AttributeError) as e:
                return f"Argomenti non validi: {e}"
        if name == "clicca":
            screen.prepare(args)  # un clic su un'altra finestra: la porta davanti prima di valutarlo
        risky = t["rischioso"](args) if callable(t["rischioso"]) else t["rischioso"]
        if risky:
            target = win32gui.GetForegroundWindow()
            if not self._confirm(tools.describe_call(name, args)):
                log.info("Annullato dall'utente")
                return self._note(name, args, "L'utente ha annullato l'azione")
            # Per confermare l'utente può aver cliccato la console o un'altra finestra: l'azione
            # confermata va fatta dove è stata mostrata, o non va fatta.
            if win32gui.GetForegroundWindow() != target and win32gui.IsWindow(target):
                tools.bring_to_front(target)
                time.sleep(0.4)
            if win32gui.GetForegroundWindow() != target:
                return self._note(name, args, "Errore: la finestra è cambiata durante la conferma, non ho eseguito "
                                              "l'azione")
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
            result = f"Aspettato {time.monotonic() - t0:.0f} secondi"
            if before and after:
                result += "\n" + screen.effect(before, after, waiting=True)
            change = screen.delta(before, after) if before and after else None
        else:
            try:
                result = str(t["fn"](**args))[:6000]
            except Exception as e:
                log.exception("Errore in %s", name)
                result = f"Errore: {e}"
            change, after = None, None
            if before and not result.startswith(_FAILED):
                try:
                    after = screen.observe(before, wait)
                    effect = screen.effect(before, after)
                    if "nessun cambiamento visibile" in effect:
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
            return "La memoria delle app è spenta nelle impostazioni di Grillo: non annoto niente"
        snap = screen.work_snapshot()
        if not snap or not str(nota).strip():
            return "Non riesco a capire in quale app sei"
        app = memory.MAPPA.note(snap, str(nota))
        log.info("Nota su %s: %s", app, nota)
        return f"Annotato per {app}"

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
            return ("Effetto: niente di visibile, come previsto: il salvataggio di un file che ha già un nome non si "
                    "vede (se servisse un nome, comparirebbe la finestra «Salva con nome»).")
        moves = [c - {"ctrl", "shift"} for c in combos]
        if moves and all(m and m <= _NAV_KEYS for m in moves):
            return ("Effetto: niente di visibile, come previsto: lo spostamento del cursore o della selezione non "
                    "si vede. Prosegui, per esempio scrivendo.")
    if name == "clicca":
        clicked = re.match(r"Cliccato \[\d+\] campo di testo «(.*?)» in «", result)
        if clicked and after and after.focus.startswith(f"campo di testo «{clicked.group(1)}»"):
            return "Effetto: niente di visibile: il campo era già quello attivo, puoi scrivere."
    return ""


def _looks_complex(text: str) -> bool:
    """Indizio grossolano: più azioni in fila ("apri X, cerca Y, poi Z") o una richiesta lunga."""
    return bool(_MULTI.search(text)) or text.count(",") >= 2 or len(text.split()) >= 25


def _strip_think(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()


def _user() -> str:
    import getpass

    return getpass.getuser()
