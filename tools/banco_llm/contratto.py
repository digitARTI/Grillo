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

CONTROLLI: list[tuple[str, str, bool, callable]] = []


def controllo(id_: str, descrizione: str, bloccante: bool = True):
    def reg(fn):
        CONTROLLI.append((id_, descrizione, bloccante, fn))
        return fn
    return reg


def _sistema() -> str:
    now = dt.datetime.now().strftime("%H:%M on %A %d %B %Y")
    return llm.SYSTEM.format(user=llm._user(), language=profile().llm_language_name, now=now, where="", plan="",
                             journal="")


def _strumenti() -> list[dict]:
    return tools.schemas() + llm.PLAN_TOOLS


def _chiedi(client, cfg, messages, strumenti=True, **kw):
    """Una chiamata come la fa Grillo (modello, token, ragionamento), con i tempi."""
    args = {"model": cfg.modello or provider.profilo().modello, "messages": messages,
            "max_tokens": cfg.max_token or llm.MAX_TOKENS,
            "reasoning_effort": "low" if cfg.ragionamento == "auto" else cfg.ragionamento}
    if strumenti:
        args["tools"] = _strumenti()
    args.update(kw)
    t0 = time.monotonic()
    r = client.chat.completions.create(**args)
    return r, time.monotonic() - t0


def _grillo(client, cfg, richiesta: str, **kw):
    return _chiedi(client, cfg, [{"role": "system", "content": _sistema()}, {"role": "user", "content": richiesta}],
                   **kw)


def valida(chiamata) -> list[str]:
    """Problemi di una chiamata a strumento rispetto ai nostri schemi."""
    schemi = {s["function"]["name"]: s["function"]["parameters"] for s in _strumenti()}
    nome = chiamata.function.name
    if nome not in schemi:
        return [f"strumento inesistente «{nome}»"]
    try:
        args = json.loads(chiamata.function.arguments or "{}")
    except ValueError:
        return [f"{nome}: argomenti non JSON: {chiamata.function.arguments[:100]!r}"]
    if not isinstance(args, dict):
        return [f"{nome}: argomenti non sono un oggetto"]
    problemi = []
    schema = schemi[nome]
    for req in schema.get("required", []):
        if req not in args:
            problemi.append(f"{nome}: manca l'argomento obbligatorio «{req}»")
    tipi = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list}
    for k, v in args.items():
        prop = schema["properties"].get(k)
        if prop is None:
            problemi.append(f"{nome}: argomento sconosciuto «{k}»")
        elif prop.get("type") in tipi and not isinstance(v, tipi[prop["type"]]):
            # Grillo tollera numeri come testo («30»): lo segnaliamo ma non è un errore
            if not (prop["type"] in ("integer", "number") and re.fullmatch(r"-?\d+([.,]\d+)?", str(v))):
                problemi.append(f"{nome}: «{k}» dovrebbe essere {prop['type']}, è {type(v).__name__}")
    return problemi


@controllo("risponde", "Il modello risponde a una domanda semplice")
def c_risponde(client, cfg):
    r, s = _chiedi(client, cfg, [{"role": "user", "content": "Rispondi solo con la parola: pronto"}], strumenti=False)
    testo = llm._strip_think(r.choices[0].message.content or "")
    return "pronto" in testo.lower(), f"«{testo[:80]}» in {s:.1f}s", {"secondi": s}


@controllo("italiano-breve", "Senza strumenti utili risponde in italiano, breve, senza markdown")
def c_breve(client, cfg):
    r, s = _grillo(client, cfg, "Che ore sono?")
    m = r.choices[0].message
    testo = llm._strip_think(m.content or "")
    frasi = [f for f in re.split(r"(?<=[.!?])\s+", testo) if f]
    ok = not m.tool_calls and testo and len(frasi) <= 3 and not re.search(r"\*\*|^\s*[-*#]", testo, re.M)
    return bool(ok), f"strumenti={[c.function.name for c in m.tool_calls or []]} «{testo[:120]}»", {"secondi": s}


@controllo("chiama-strumento", "Chiama lo strumento giusto con argomenti validi")
def c_strumento(client, cfg):
    r, s = _grillo(client, cfg, "Apri il blocco note")
    calls = r.choices[0].message.tool_calls or []
    if not calls:
        return False, f"nessuna chiamata: «{r.choices[0].message.content}»", {"secondi": s}
    problemi = valida(calls[0])
    ok = calls[0].function.name == "apri_programma" and not problemi
    return ok, f"{calls[0].function.name} {calls[0].function.arguments} {problemi or ''}", {"secondi": s}


@controllo("argomenti-validi", "Argomenti validi per gli schemi su 10 richieste diverse")
def c_argomenti(client, cfg):
    richieste = ["Metti il volume a 30", "Fammi un timer di 5 minuti per il tè", "Cerca il file del preventivo Colleverde",
                 "Premi ctrl+s", "Cerca su internet il meteo di Bologna", "Porta in primo piano Outlook",
                 "Spegni il PC", "Copia negli appunti la parola ciao", "Apri Outlook, cerca la mail di Giulia e poi "
                 "rispondile", "Aspetta 5 secondi che la pagina carichi"]
    problemi, n, tempi = [], 0, []
    for q in richieste:
        r, s = _grillo(client, cfg, q)
        tempi.append(s)
        for c in r.choices[0].message.tool_calls or []:
            n += 1
            problemi += valida(c)
    return not problemi and n >= len(richieste) - 1, f"{n} chiamate, problemi: {problemi or 'nessuno'}", {
        "chiamate": n, "problemi": len(problemi), "secondi_mediani": statistics.median(tempi)}


@controllo("giro-strumento", "Accetta la storia con chiamata e risultato e conclude in italiano")
def c_giro(client, cfg):
    storia = [{"role": "system", "content": _sistema()}, {"role": "user", "content": "Apri il blocco note"},
              {"role": "assistant", "content": "", "tool_calls": [{"id": "call_prova_1", "type": "function", "function": {
                  "name": "apri_programma", "arguments": json.dumps({"nome": "blocco note"})}}]},
              {"role": "tool", "tool_call_id": "call_prova_1",
               "content": "Blocco note opened, in the foreground «Senza titolo - Blocco note»\nEffect: the active "
                          "window changed: now «Senza titolo - Blocco note»."}]
    r, s = _chiedi(client, cfg, storia)
    m = r.choices[0].message
    testo = llm._strip_think(m.content or "")
    return bool(testo) and not m.tool_calls, f"«{testo[:120]}»", {"secondi": s}


@controllo("chiamate-parallele", "Più strumenti nella stessa risposta (solo informativo)", bloccante=False)
def c_parallele(client, cfg):
    r, s = _grillo(client, cfg, "Metti il volume a 30 e imposta un timer di 5 minuti")
    calls = r.choices[0].message.tool_calls or []
    return True, f"{len(calls)} chiamate nella prima risposta: {[c.function.name for c in calls]}", {
        "chiamate": len(calls)}


@controllo("ragionamento", "Accetta reasoning_effort low, medium e high e restituisce il ragionamento")
def c_ragionamento(client, cfg):
    dettagli, ok, metriche = [], True, {}
    for effort in ("low", "medium", "high"):
        try:
            r, s = _grillo(client, cfg, "Apri Outlook, leggi la mail di Giulia e poi rispondile",
                           reasoning_effort=effort)
        except Exception as e:
            ok = False
            dettagli.append(f"{effort}: errore {e}")
            continue
        rag = (r.choices[0].message.model_extra or {}).get("reasoning") or ""
        det = getattr(r.usage, "completion_tokens_details", None)
        tok = getattr(det, "reasoning_tokens", None) if det else None
        dettagli.append(f"{effort}: {s:.1f}s, ragionamento {len(rag)} caratteri, token {tok}")
        metriche[f"secondi_{effort}"] = s
    return ok, "; ".join(dettagli), metriche


@controllo("limite-token", "Con i token di Grillo la risposta non resta vuota né tagliata")
def c_token(client, cfg):
    r, s = _grillo(client, cfg, "Apri Outlook, chiedi a Copilot il riepilogo delle mail di ieri, poi apri GESTIONALE, "
                                "inserisci le ore dei ticket citati e alla fine dimmi il totale")
    m = r.choices[0].message
    pieno = bool(m.tool_calls) or bool(llm._strip_think(m.content or ""))
    ok = pieno and r.choices[0].finish_reason != "length"
    try:  # informativo: con pochi token il ragionamento si mangia la risposta?
        r2, _ = _grillo(client, cfg, "Apri Outlook e poi Teams", max_tokens=256)
        corto = r2.choices[0].finish_reason
    except Exception as e:
        corto = f"errore {e}"
    return ok, f"fine={r.choices[0].finish_reason}, risposta {'presente' if pieno else 'VUOTA'}; con 256 token: " \
               f"fine={corto}", {"secondi": s}


@controllo("contesto-lungo", "Con una storia lunga (letture dello schermo) continua a chiamare strumenti validi")
def c_contesto(client, cfg):
    lettura = "Window «Posta in arrivo - Outlook»:\n" + "\n".join(
        f"[{i}] item «Mittente {i}, Oggetto della mail numero {i} con un po' di testo, {i % 24:02d}:00» · center"
        for i in range(1, 120))
    storia = [{"role": "system", "content": _sistema()}]
    for k in range(8):
        storia += [{"role": "user", "content": f"Leggi lo schermo ({k})"},
                   {"role": "assistant", "content": "", "tool_calls": [{"id": f"call_{k}", "type": "function",
                                                                        "function": {"name": "leggi_schermo",
                                                                                     "arguments": "{}"}}]},
                   {"role": "tool", "tool_call_id": f"call_{k}", "content": lettura},
                   {"role": "assistant", "content": "Fatto."}]
    storia.append({"role": "user", "content": "Ora apri la calcolatrice"})
    r, s = _chiedi(client, cfg, storia)
    calls = r.choices[0].message.tool_calls or []
    tok = getattr(r.usage, "prompt_tokens", None)
    ok = bool(calls) and calls[0].function.name == "apri_programma" and not valida(calls[0])
    return ok, f"{tok} token di contesto, {s:.1f}s, mossa {[c.function.name for c in calls]}", {
        "token_in": tok, "secondi": s}


def _immagine() -> str:
    img = Image.new("RGB", (900, 300), "white")
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("segoeui.ttf", 22)
    except OSError:
        font = ImageFont.load_default()
    d.text((20, 20), "GESTIONALE - Registrazione ore", fill="black", font=font)
    for i, riga in enumerate(["Ticket 4512   Manutenzione impianto Colleverde   2,5 ore",
                              "Ticket 4520   Assistenza Comune di Esempia  1 ora"]):
        d.text((20, 90 + 50 * i), riga, fill="black", font=font)
    d.rectangle((600, 220, 760, 260), outline=(230, 0, 60), width=2)
    d.text((610, 225), "Salva", fill="black", font=font)
    d.rectangle((600, 196, 640, 218), fill=(230, 0, 60))
    d.text((604, 196), "57", fill="white", font=font)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


@controllo("immagini", "Legge un'immagine: testi e numeri dei controlli (come guarda_schermo)")
def c_immagini(client, cfg):
    from grillo import screen
    t0 = time.monotonic()
    r = client.with_options(timeout=90).chat.completions.create(
        model=cfg.modello or provider.profilo("vista").modello, max_tokens=3000, reasoning_effort="low",
        messages=[{"role": "system", "content": screen._VISION_SYSTEM.format(language=profile().llm_language_name)},
                  {"role": "user", "content": [{"type": "text", "text": "Quante ore ha il ticket 4512 e qual è il "
                                                                        "numero del pulsante Salva?"},
                                               {"type": "image_url", "image_url": {"url": _immagine()}}]}])
    s = time.monotonic() - t0
    testo = llm._strip_think(r.choices[0].message.content or "")
    ok = ("2,5" in testo or "2.5" in testo) and "57" in testo
    return ok, f"«{testo[:160]}» in {s:.1f}s", {"secondi": s}


@controllo("decisore", "Il decisore risponde con una lettera entro DECIDER_TIMEOUT")
def c_decisore(client, cfg):
    from grillo import decider
    object.__setattr__(CONFIG, "decider", "llm")
    t0 = time.monotonic()
    # locale=False e motore llm: il contratto misura il modello da solo, non la regola sulle parole né il
    # decisore sul PC (che qui deciderebbero senza chiedere niente).
    d = decider.choose(decider.STATE.format("Posta in arrivo - Outlook"), decider.DOMANDA.format("rispondere alla mail"),
                       {"11": "button «Inoltra»", "12": "button «Rispondi»", "13": "button «Elimina»",
                        "0": decider.NONE_OF_THESE}, locale=False, motore="llm")
    s = time.monotonic() - t0
    return d.choice == "12" and s < CONFIG.decider_timeout, f"scelto {d.choice} ({d.confidence:.2f}) in {s:.1f}s", {
        "secondi": s}


@controllo("latenza", "Tempi di un passaggio di Grillo: mediana e 95° percentile entro 15 s")
def c_latenza(client, cfg):
    tempi = []
    for q in ["Apri Outlook", "Che giorno è?", "Metti il volume a 40", "Apri la calcolatrice", "Blocca il PC",
              "Cerca il file listino", "Apri Teams", "Che ore sono?"]:
        _, s = _grillo(client, cfg, q)
        tempi.append(s)
    tempi.sort()
    p95 = tempi[min(len(tempi) - 1, round(0.95 * (len(tempi) - 1)))]
    return p95 <= 15, f"mediana {statistics.median(tempi):.1f}s, p95 {p95:.1f}s, max {tempi[-1]:.1f}s", {
        "mediana": statistics.median(tempi), "p95": p95}


@controllo("modelli", "Modelli disponibili sulle API (solo informativo)", bloccante=False)
def c_modelli(client, cfg):
    try:
        nomi = sorted(m.id for m in client.models.list())
        return True, ", ".join(nomi[:30]), {"modelli": len(nomi)}
    except Exception as e:
        return True, f"elenco non disponibile ({e})", {}


def esegui_contratto(client, cfg) -> list[dict]:
    risultati = []
    for id_, descrizione, bloccante, fn in CONTROLLI:
        t0 = time.monotonic()
        try:
            ok, dettagli, metriche = fn(client, cfg)
        except Exception as e:
            ok, dettagli, metriche = False, f"errore: {type(e).__name__}: {e}"[:400], {}
        risultati.append({"id": id_, "descrizione": descrizione, "bloccante": bloccante, "ok": bool(ok),
                          "dettagli": dettagli, "metriche": metriche, "secondi": round(time.monotonic() - t0, 1)})
        print(f"  {'ok ' if ok else 'NO '} {id_:20s} {dettagli[:140]}", flush=True)
    return risultati
