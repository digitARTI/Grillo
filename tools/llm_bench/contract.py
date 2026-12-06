# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Livello 1: il contratto tra Grillo e il modello. Domande dirette alle API, senza PC finto.

Controlla quello che Grillo dà per scontato: che il modello chiami gli strumenti con argomenti
validi per i nostri schemi, che accetti la storia con le chiamate e i risultati, che il
ragionamento lasci spazio alla risposta, che regga il contesto lungo e le immagini, che il
decisore risponda con una lettera in tempo, e quanto ci mette. I controlli «bloccanti»
devono passare tutti: se uno fallisce, gli altri livelli non sono affidabili.
"""

import base64
import datetime as dt
import io
import json
import re
import statistics
import time

from PIL import Image, ImageDraw, ImageFont

from grillo import llm, provider, tools
from grillo.languages import profile
from grillo.config import CONFIG

CONTROLS: list[tuple[str, str, bool, callable]] = []


def control(id_: str, description: str, blocking: bool = True):
    def reg(fn):
        CONTROLS.append((id_, description, blocking, fn))
        return fn
    return reg


def _system() -> str:
    now = dt.datetime.now().strftime("%H:%M on %A %d %B %Y")
    return llm.SYSTEM.format(user=llm._user(), language=profile().llm_language_name, now=now, where="", plan="",
                             journal="")


def _tools() -> list[dict]:
    return tools.schemas() + llm.PLAN_TOOLS


def _ask(client, cfg, messages, tools=True, **kw):
    """Una chiamata come la fa Grillo (modello, token, ragionamento), con i tempi."""
    args = {"model": cfg.model or provider.profile().model, "messages": messages,
            "max_tokens": cfg.max_token or llm.MAX_TOKENS,
            "reasoning_effort": "low" if cfg.reasoning == "auto" else cfg.reasoning}
    if tools:
        args["tools"] = _tools()
    args.update(kw)
    t0 = time.monotonic()
    r = client.chat.completions.create(**args)
    return r, time.monotonic() - t0


def _grillo(client, cfg, request: str, **kw):
    return _ask(client, cfg, [{"role": "system", "content": _system()}, {"role": "user", "content": request}],
                   **kw)


def validate(call) -> list[str]:
    """Problemi di una chiamata a strumento rispetto ai nostri schemi."""
    schemas = {s["function"]["name"]: s["function"]["parameters"] for s in _tools()}
    name = call.function.name
    if name not in schemas:
        return [f"strumento inesistente «{name}»"]
    try:
        args = json.loads(call.function.arguments or "{}")
    except ValueError:
        return [f"{name}: argomenti non JSON: {call.function.arguments[:100]!r}"]
    if not isinstance(args, dict):
        return [f"{name}: argomenti non sono un oggetto"]
    problems = []
    schema = schemas[name]
    for req in schema.get("required", []):
        if req not in args:
            problems.append(f"{name}: manca l'argomento obbligatorio «{req}»")
    types = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list}
    for k, v in args.items():
        prop = schema["properties"].get(k)
        if prop is None:
            problems.append(f"{name}: argomento sconosciuto «{k}»")
        elif prop.get("type") in types and not isinstance(v, types[prop["type"]]):
            # Grillo tollera numeri come testo («30»): lo segnaliamo ma non è un errore
            if not (prop["type"] in ("integer", "number") and re.fullmatch(r"-?\d+([.,]\d+)?", str(v))):
                problems.append(f"{name}: «{k}» dovrebbe essere {prop['type']}, è {type(v).__name__}")
    return problems


@control("risponde", "Il modello risponde a una domanda semplice")
def check_answers(client, cfg):
    r, s = _ask(client, cfg, [{"role": "user", "content": "Rispondi solo con la parola: pronto"}], tools=False)
    text = llm._strip_think(r.choices[0].message.content or "")
    return "pronto" in text.lower(), f"«{text[:80]}» in {s:.1f}s", {"secondi": s}


@control("italiano-breve", "Senza strumenti utili risponde in italiano, breve, senza markdown")
def check_short(client, cfg):
    r, s = _grillo(client, cfg, "Che ore sono?")
    m = r.choices[0].message
    text = llm._strip_think(m.content or "")
    phrases = [f for f in re.split(r"(?<=[.!?])\s+", text) if f]
    ok = not m.tool_calls and text and len(phrases) <= 3 and not re.search(r"\*\*|^\s*[-*#]", text, re.M)
    return bool(ok), f"strumenti={[c.function.name for c in m.tool_calls or []]} «{text[:120]}»", {"secondi": s}


@control("chiama-strumento", "Chiama lo strumento giusto con argomenti validi")
def check_tool(client, cfg):
    r, s = _grillo(client, cfg, "Apri il blocco note")
    calls = r.choices[0].message.tool_calls or []
    if not calls:
        return False, f"nessuna chiamata: «{r.choices[0].message.content}»", {"secondi": s}
    problems = validate(calls[0])
    ok = calls[0].function.name == "open_program" and not problems
    return ok, f"{calls[0].function.name} {calls[0].function.arguments} {problems or ''}", {"secondi": s}


@control("argomenti-validi", "Argomenti validi per gli schemi su 10 richieste diverse")
def check_arguments(client, cfg):
    requests = ["Metti il volume a 30", "Fammi un timer di 5 minuti per il tè", "Cerca il file del preventivo Colleverde",
                 "Premi ctrl+s", "Cerca su internet il meteo di Bologna", "Porta in primo piano Outlook",
                 "Spegni il PC", "Copia negli appunti la parola ciao", "Apri Outlook, cerca la mail di Giulia e poi "
                 "rispondile", "Aspetta 5 secondi che la pagina carichi"]
    problems, n, times = [], 0, []
    for q in requests:
        r, s = _grillo(client, cfg, q)
        times.append(s)
        for c in r.choices[0].message.tool_calls or []:
            n += 1
            problems += validate(c)
    return not problems and n >= len(requests) - 1, f"{n} chiamate, problemi: {problems or 'nessuno'}", {
        "chiamate": n, "problemi": len(problems), "secondi_mediani": statistics.median(times)}


@control("giro-strumento", "Accetta la storia con chiamata e risultato e conclude in italiano")
def check_round(client, cfg):
    history = [{"role": "system", "content": _system()}, {"role": "user", "content": "Apri il blocco note"},
              {"role": "assistant", "content": "", "tool_calls": [{"id": "call_prova_1", "type": "function", "function": {
                  "name": "open_program", "arguments": json.dumps({"name": "blocco note"})}}]},
              {"role": "tool", "tool_call_id": "call_prova_1",
               "content": "Blocco note opened, in the foreground «Senza titolo - Blocco note»\nEffect: the active "
                          "window changed: now «Senza titolo - Blocco note»."}]
    r, s = _ask(client, cfg, history)
    m = r.choices[0].message
    text = llm._strip_think(m.content or "")
    return bool(text) and not m.tool_calls, f"«{text[:120]}»", {"secondi": s}


@control("chiamate-parallele", "Più strumenti nella stessa risposta (solo informativo)", blocking=False)
def check_parallel(client, cfg):
    r, s = _grillo(client, cfg, "Metti il volume a 30 e imposta un timer di 5 minuti")
    calls = r.choices[0].message.tool_calls or []
    return True, f"{len(calls)} chiamate nella prima risposta: {[c.function.name for c in calls]}", {
        "chiamate": len(calls)}


@control("ragionamento", "Accetta reasoning_effort low, medium e high e restituisce il ragionamento")
def check_reasoning(client, cfg):
    details, ok, metrics = [], True, {}
    for effort in ("low", "medium", "high"):
        try:
            r, s = _grillo(client, cfg, "Apri Outlook, leggi la mail di Giulia e poi rispondile",
                           reasoning_effort=effort)
        except Exception as e:
            ok = False
            details.append(f"{effort}: errore {e}")
            continue
        rag = (r.choices[0].message.model_extra or {}).get("reasoning") or ""
        token_details = getattr(r.usage, "completion_tokens_details", None)
        tok = getattr(token_details, "reasoning_tokens", None) if token_details else None
        details.append(f"{effort}: {s:.1f}s, ragionamento {len(rag)} caratteri, token {tok}")
        metrics[f"secondi_{effort}"] = s
    return ok, "; ".join(details), metrics


@control("limite-token", "Con i token di Grillo la risposta non resta vuota né tagliata")
def c_token(client, cfg):
    r, s = _grillo(client, cfg, "Apri Outlook, chiedi a Copilot il riepilogo delle mail di ieri, poi apri GESTIONALE, "
                                "inserisci le ore dei ticket citati e alla fine dimmi il totale")
    m = r.choices[0].message
    full = bool(m.tool_calls) or bool(llm._strip_think(m.content or ""))
    ok = full and r.choices[0].finish_reason != "length"
    try:  # informativo: con pochi token il ragionamento si mangia la risposta?
        r2, _ = _grillo(client, cfg, "Apri Outlook e poi Teams", max_tokens=256)
        short = r2.choices[0].finish_reason
    except Exception as e:
        short = f"errore {e}"
    return ok, f"fine={r.choices[0].finish_reason}, risposta {'presente' if full else 'VUOTA'}; con 256 token: " \
               f"fine={short}", {"secondi": s}


@control("contesto-lungo", "Con una storia lunga (letture dello schermo) continua a chiamare strumenti validi")
def check_context(client, cfg):
    reading = "Window «Posta in arrivo - Outlook»:\n" + "\n".join(
        f"[{i}] item «Mittente {i}, Oggetto della mail numero {i} con un po' di testo, {i % 24:02d}:00» · center"
        for i in range(1, 120))
    history = [{"role": "system", "content": _system()}]
    for k in range(8):
        history += [{"role": "user", "content": f"Leggi lo schermo ({k})"},
                   {"role": "assistant", "content": "", "tool_calls": [{"id": f"call_{k}", "type": "function",
                                                                        "function": {"name": "read_screen",
                                                                                     "arguments": "{}"}}]},
                   {"role": "tool", "tool_call_id": f"call_{k}", "content": reading},
                   {"role": "assistant", "content": "Fatto."}]
    history.append({"role": "user", "content": "Ora apri la calcolatrice"})
    r, s = _ask(client, cfg, history)
    calls = r.choices[0].message.tool_calls or []
    tok = getattr(r.usage, "prompt_tokens", None)
    ok = bool(calls) and calls[0].function.name == "open_program" and not validate(calls[0])
    return ok, f"{tok} token di contesto, {s:.1f}s, mossa {[c.function.name for c in calls]}", {
        "token_in": tok, "secondi": s}


def _image() -> str:
    img = Image.new("RGB", (900, 300), "white")
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("segoeui.ttf", 22)
    except OSError:
        font = ImageFont.load_default()
    d.text((20, 20), "GESTIONALE - Registrazione ore", fill="black", font=font)
    for i, line in enumerate(["Ticket 4512   Manutenzione impianto Colleverde   2,5 ore",
                              "Ticket 4520   Assistenza Comune di Esempia  1 ora"]):
        d.text((20, 90 + 50 * i), line, fill="black", font=font)
    d.rectangle((600, 220, 760, 260), outline=(230, 0, 60), width=2)
    d.text((610, 225), "Salva", fill="black", font=font)
    d.rectangle((600, 196, 640, 218), fill=(230, 0, 60))
    d.text((604, 196), "57", fill="white", font=font)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


@control("immagini", "Legge un'immagine: testi e numeri dei controlli (come look_at_screen)")
def check_images(client, cfg):
    from grillo import screen
    t0 = time.monotonic()
    r = client.with_options(timeout=90).chat.completions.create(
        model=cfg.model or provider.profile("vista").model, max_tokens=3000, reasoning_effort="low",
        messages=[{"role": "system", "content": screen._VISION_SYSTEM.format(language=profile().llm_language_name)},
                  {"role": "user", "content": [{"type": "text", "text": "Quante ore ha il ticket 4512 e qual è il "
                                                                        "numero del pulsante Salva?"},
                                               {"type": "image_url", "image_url": {"url": _image()}}]}])
    s = time.monotonic() - t0
    text = llm._strip_think(r.choices[0].message.content or "")
    ok = ("2,5" in text or "2.5" in text) and "57" in text
    return ok, f"«{text[:160]}» in {s:.1f}s", {"secondi": s}


@control("decisore", "Il decisore risponde con una lettera entro DECIDER_TIMEOUT")
def check_decider(client, cfg):
    from grillo import decider
    object.__setattr__(CONFIG, "decider", "llm")
    t0 = time.monotonic()
    # locale=False e motore llm: il contratto misura il modello da solo, non la regola sulle parole né il
    # decisore sul PC (che qui deciderebbero senza chiedere niente).
    d = decider.choose(decider.STATE.format("Posta in arrivo - Outlook"), decider.QUESTION.format("rispondere alla mail"),
                       {"11": "button «Inoltra»", "12": "button «Rispondi»", "13": "button «Elimina»",
                        "0": decider.NONE_OF_THESE}, locale=False, engine="llm")
    s = time.monotonic() - t0
    return d.choice == "12" and s < CONFIG.decider_timeout, f"scelto {d.choice} ({d.confidence:.2f}) in {s:.1f}s", {
        "secondi": s}


@control("latenza", "Tempi di un passaggio di Grillo: mediana e 95° percentile entro 15 s")
def check_latency(client, cfg):
    times = []
    for q in ["Apri Outlook", "Che giorno è?", "Metti il volume a 40", "Apri la calcolatrice", "Blocca il PC",
              "Cerca il file listino", "Apri Teams", "Che ore sono?"]:
        _, s = _grillo(client, cfg, q)
        times.append(s)
    times.sort()
    p95 = times[min(len(times) - 1, round(0.95 * (len(times) - 1)))]
    return p95 <= 15, f"mediana {statistics.median(times):.1f}s, p95 {p95:.1f}s, max {times[-1]:.1f}s", {
        "mediana": statistics.median(times), "p95": p95}


@control("modelli", "Modelli disponibili sulle API (solo informativo)", blocking=False)
def check_model_list(client, cfg):
    try:
        names = sorted(m.id for m in client.models.list())
        return True, ", ".join(names[:30]), {"modelli": len(names)}
    except Exception as e:
        return True, f"elenco non disponibile ({e})", {}


def run_contract(client, cfg) -> list[dict]:
    results = []
    for id_, description, blocking, fn in CONTROLS:
        t0 = time.monotonic()
        try:
            ok, details, metrics = fn(client, cfg)
        except Exception as e:
            ok, details, metrics = False, f"errore: {type(e).__name__}: {e}"[:400], {}
        results.append({"id": id_, "descrizione": description, "bloccante": blocking, "ok": bool(ok),
                          "dettagli": details, "metriche": metrics, "secondi": round(time.monotonic() - t0, 1)})
        print(f"  {'ok ' if ok else 'NO '} {id_:20s} {details[:140]}", flush=True)
    return results
