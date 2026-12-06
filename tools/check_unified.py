# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove dell'applicazione unica (fasi 2-6 del piano): senza tasti veri e con la voce muta.

    .venv\\Scripts\\python tools\\check_unified.py            canale, voce, comandi detti, dizionario
    .venv\\Scripts\\python tools\\check_unified.py --intero   in più Grillo intero: supervisore vero,
                                                          nucleo e assistente veri (il modello: 2-3
                                                          domande), questa prova fa l'interfaccia

Con --esito FILE scrive anche l'esito per passo (JSON).

Con --intero il nucleo mette l'hook di tastiera (tasto Grillo: solo Ins, per disturbare poco) e
la voce resta muta (GRILLO_MUTO=1). Le impostazioni sono in una cartella temporanea.
"""

import argparse
import os
import queue
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.append(str(Path(__file__).resolve().parent))

import outcome  # noqa: E402

if __name__ == "__main__":
    outcome.remove_old(sys.argv[1:])  # prima di ciò che può rompersi: un esito vecchio non deve restare

TMP = Path(tempfile.mkdtemp(prefix="grillo-unica-"))
os.environ["GRILLO_IMPOSTAZIONI"] = str(TMP / "impostazioni.json")
os.environ["GRILLO_CRITERI"] = "nessuno"
os.environ["GRILLO_MUTO"] = "1"
(TMP / "impostazioni.json").write_text('{"versione": 1, "valori": {"tastiera.tasto_grillo": "ins", '
                                       '"generale.guida_fatta": true}}', encoding="utf-8")

import numpy as np  # noqa: E402

outcomes: list[dict] = []


def step(name: str, ok, detail_text: str = "") -> None:
    outcomes.append({"nome": name, "ok": bool(ok), "detto": str(detail_text)})
    print(f"{'ok' if ok else 'NO'}  {name}" + (f"  [{detail_text}]" if detail_text else ""), flush=True)


# --- canale ---------------------------------------------------------------------------------------

def check_channel() -> None:
    from grillo import channel

    arrived: queue.Queue = queue.Queue()
    hub = channel.Hub(lambda since, msg, data: arrived.put((since, msg)))
    os.environ.update(hub.environment())
    to_core: queue.Queue = queue.Queue()
    core = channel.Link("nucleo", lambda m, d: to_core.put((m, d)))
    assistant_q: queue.Queue = queue.Queue()
    assistant = channel.Link("assistente", lambda m, d: assistant_q.put((m, d)))
    linked = {arrived.get(timeout=3)[0], arrived.get(timeout=3)[0]}
    step("canale: i figli si collegano", linked == {"nucleo", "assistente"})

    audio = np.arange(48000, dtype=np.int16)
    assistant.send({"t": "parla_audio", "a": "nucleo", "id": 7, "hz": 24000}, audio.tobytes())
    m, d = to_core.get(timeout=3)
    step("canale: messaggio con l'audio inoltrato", m["t"] == "parla_audio" and m["da"] == "assistente"
          and np.array_equal(np.frombuffer(d, np.int16), audio), f"{len(d)} byte")

    def respond():
        m, _ = to_core.get(timeout=3)
        core.reply(m, **{"finestra": "Prova", "focus": "Invia, pulsante"})

    threading.Thread(target=respond, daemon=True).start()
    t0 = time.perf_counter()
    r = assistant.ask({"t": "contesto?", "a": "nucleo"}, wait=3)
    step("canale: domanda e risposta", r and r.get("focus") == "Invia, pulsante",
          f"{(time.perf_counter() - t0) * 1000:.1f} ms")
    t0 = time.perf_counter()
    r = assistant.ask({"t": "scansati", "a": "interfaccia"}, wait=3)
    step("canale: domanda a chi non c'è torna subito", r is None and time.perf_counter() - t0 < 1,
          f"{(time.perf_counter() - t0) * 1000:.0f} ms")

    assistant.send({"t": "stato?", "a": "supervisore"})
    since, m = arrived.get(timeout=3)
    step("canale: i messaggi al supervisore arrivano a lui", since == "assistente" and m["t"] == "stato?")

    address, _ = os.environ[channel.ENVIRONMENT].split("|")
    try:
        from multiprocessing.connection import Client

        Client(address, "AF_PIPE", authkey=b"x" * 32)
        refused = False
    except Exception:
        refused = True
    step("canale: chi non ha la chiave non entra", refused)

    n = 2000
    t0 = time.perf_counter()
    for i in range(n):
        assistant.send({"t": "livello", "a": "nucleo", "v": i})
    last = None
    while last is None or last["v"] != n - 1:
        last = to_core.get(timeout=5)[0]
    dt = time.perf_counter() - t0
    step("canale: 2000 messaggi in ordine", last["v"] == n - 1, f"{dt * 1e6 / n:.0f} µs a messaggio")
    core.close()
    assistant.close()
    del os.environ[channel.ENVIRONMENT]


# --- voce a due canali ----------------------------------------------------------------------------

def check_voice() -> None:
    from grillo.speech import Speaker

    spoken_texts: queue.Queue = queue.Queue()
    v = Speaker(mute=True)
    v.on_spoken = lambda n, outcome: spoken_texts.put((n, outcome))
    step("voce: pronta", v._ready.wait(30), v.engine)
    hz = 24000
    t = np.arange(hz * 2) / hz  # due secondi di «risposta»
    answer = (np.sin(2 * np.pi * 220 * t) * 8000).astype(np.int16)
    v.play_assistant(1, answer, hz)
    time.sleep(0.3)
    v.say("Invia, pulsante", interrupt=True)  # un focus mentre l'assistente parla: la lettura passa avanti
    v.wait_for(5)
    still = v.assistant_speaks()
    step("voce: la lettura passa davanti e la risposta aspetta", still and list(v.spoken)[-1] == "Invia, pulsante")
    n, outcome = spoken_texts.get(timeout=6)
    step("voce: poi la risposta finisce", (n, outcome) == (1, "finito"))

    v.play_assistant(2, answer, hz)
    time.sleep(0.2)
    v.silence()  # un tasto dell'utente
    n, outcome = spoken_texts.get(timeout=3)
    step("voce: un tasto zittisce anche la risposta", (n, outcome) == (2, "interrotto") and not v.assistant_speaks())

    v.say_assistant("Questa è la risposta detta con la voce del lettore.", 3)
    n, outcome = spoken_texts.get(timeout=15)
    step("voce: la voce del lettore dice la risposta", (n, outcome) == (3, "finito"))

    v.prepare(["a", "b", "punto"])
    t0 = time.monotonic()
    while sum(1 for k in v._cache if k[1] == v.speed) < 3 and time.monotonic() - t0 < 12:
        time.sleep(0.1)
    v.say("punto")
    v.wait_for(3)
    ready = sum(1 for k in v._cache if k[1] == v.speed)
    step("voce: frasi brevi pronte in anticipo", v.engine == "piper" and ready >= 3,
          f"{ready} pronte, «punto» in {(v.measures[-1][1] if v.measures else 0):.0f} ms" if v.engine == "piper"
          else f"non provato: il motore è «{v.engine}», non piper")
    v.sound("ascolto")
    step("voce: suono breve", v.play())


def check_confirm() -> None:
    """La conferma a voce del nucleo, senza hook: un Lettore finto con i soli pezzi che servono."""
    from grillo.reader import Reader
    from grillo.keys import VK

    class Fake:
        def __init__(self):
            self.spoken_texts, self.sent, self.capture = [], [], None

        def say(self, text, **_):
            self.spoken_texts.append(text)

        def send(self, msg):
            self.sent.append(msg)

    l = Reader.__new__(Reader)
    l.voice = l.keys = l.channel = Fake()
    l._q = queue.Queue()
    l._confirm_asked = None
    l._ask_confirm("Invio la mail a Mario")
    t = l._confirm_asked
    step("conferma: la domanda si dice subito e i tasti vanno al lettore",
          "Invio la mail a Mario" in l.voice.spoken_texts[-1] and l.keys.capture is not None)
    l._confirm_key(VK["s"], t + 0.1)
    step("conferma: un tasto premuto prima di sentire la domanda non vale", not l.channel.sent)
    l._confirm_key(VK["x"], t + 1)
    step("conferma: un altro tasto ridice come rispondere", "Premi S" in l.voice.spoken_texts[-1] and not l.channel.sent)
    l._confirm_key(VK["s"], t + 1.2)
    step("conferma: S conferma e libera la tastiera", l.channel.sent[-1] == {"t": "confirm", "a": "assistente",
          "v": True, "src": "nucleo"} and l.keys.capture is None)
    l._ask_confirm("Elimino il file")
    l._confirm_key(VK["esc"], l._confirm_asked + 1)
    step("conferma: Esc annulla", l.channel.sent[-1]["v"] is False)


def check_keys_labels_backspace() -> None:
    from grillo import commands, reader
    from grillo.labels import Labels, signature
    from grillo.keys import VK

    base = commands.active_ones({})
    step("tasti: senza scelte valgono quelli di base", base == commands.COMMANDS)
    k = (False, False, VK["k"])
    new_ones = commands.active_ones({"leggi_titolo": k, "leggi_ora": None})
    old_t = (False, False, VK["t"])
    step("tasti: un comando cambia tasto e uno resta senza",
          new_ones.get(k, ("",))[0] == "leggi_titolo" and old_t not in new_ones
          and not any(m == "leggi_ora" for m, _, _ in new_ones.values())
          and new_ones[k][1] == "K", f"{new_ones.get(k)}")
    stolen = commands.active_ones({"leggi_titolo": (False, False, VK["b"])})
    step("tasti: un tasto preso a un altro comando vince", stolen[(False, False, VK["b"])][0] == "leggi_titolo")
    f = TMP / "tasti.json"
    commands.save_custom({"leggi_titolo": k, "leggi_ora": None}, f)
    step("tasti: si salvano e si rileggono", commands.custom(f) == {"leggi_titolo": k, "leggi_ora": None})
    step("tasti: nomi a voce", commands.key_name((True, True, VK["su"])) == "Control più Maiuscolo più freccia su")

    e = Labels(TMP / "etichette.json")
    d = {"pid": os.getpid(), "tipo": 50000, "id_auto": "btnAllega", "nome": "", "rect": (10, 10, 16, 16)}
    e.set(d, "Allega")
    e2 = Labels(TMP / "etichette.json")
    step("etichette: si salvano e si riconoscono dall'AutomationId", e2.name(d) == "Allega"
          and e2.name({**d, "id_auto": "altro"}) == "", signature(d) or "")
    old_cells = reader.LABELS.voices
    reader.LABELS.voices = e2.voices
    step("etichette: il lettore dice il nome imparato", reader.phrase(d) == "Allega, pulsante", reader.phrase(d))
    reader.LABELS.voices = old_cells
    e.set(d, "")
    step("etichette: un nome vuoto toglie l'etichetta", Labels(TMP / "etichette.json").name(d) == "")

    c = reader._deleted
    step("backspace: il carattere tolto dalla riga si riconosce",
          c(("ciao mondo", 5), ("ciaomondo", 4)) == " " and c(("abc", 3), ("ab", 2)) == "c")
    step("backspace: se la riga non torna, si tace",
          c(("ciao", 4), ("cia", 2)) is None and c(None, ("x", 0)) is None and c(("ciao", 0), ("ciao", 0)) is None)


def check_resample() -> None:
    from grillo.speech import _resample

    pcm = (np.random.default_rng(0).standard_normal(24000 * 4) * 3000).astype(np.int16)  # 4 s di Kokoro
    t0 = time.perf_counter()
    for _ in range(5):
        _resample(pcm, 24000, 48000)
    ms = (time.perf_counter() - t0) * 1000 / 5
    step("voce: l'audio di Kokoro si porta a 48 kHz in pochi ms", ms < 50, f"{ms:.1f} ms per 4 s di voce")


def check_route_dictionary() -> None:
    from grillo import route
    from grillo.dictionary import Pronunciation

    cases = {"Leggi il titolo.": "leggi_titolo", "Grillo, dove sono?": "dove_sono", "che ore sono": "leggi_ora",
            "Che ore sono a New York?": None, "riassumi la pagina per favore": "riassumi",
            "apri il blocco note": None, "ripeti": "ripeti_risposta"}
    wrong_cases = {f: route.command(f) for f, expected in cases.items() if route.command(f) != expected}
    step("comandi detti: la grammatica è stretta", not wrong_cases, str(wrong_cases) if wrong_cases else f"{len(cases)} frasi")
    name = "comandi detti: il classificatore capisce le parafrasi e lascia il resto al cervello"
    model = route.FOLDER / "onnx" / route.MODEL_FILE
    if model.exists():
        t0 = time.perf_counter()
        route.prepare(wait=True)
        loaded = time.perf_counter() - t0
        cases = {"mi leggi il titolo per favore": "leggi_titolo", "parla un po' più veloce": "piu_veloce",
                "che ore sono a Tokyo": None, "rallenta il video": None,
                "fammi un riassunto della riunione di ieri": None, "seleziona tutto il testo": None}
        t0 = time.perf_counter()
        wrong_cases = {f: route.command(f) for f, expected in cases.items() if route.command(f) != expected}
        ms = (time.perf_counter() - t0) * 1000 / (2 * len(cases))
        step(name, not wrong_cases,
              str(wrong_cases) if wrong_cases else f"caricato in {loaded:.1f} s, {ms:.1f} ms a frase")
        route._classifier = None
    else:  # una prova saltata è un errore
        step(name, False, f"manca il modello del classificatore: {model}")
    p = Pronunciation([{"scritto": "ACME", "detto": "a ci emme e", "maiuscole": True},
                   {"scritto": "kokoro", "detto": "Cocòro", "maiuscole": False}])
    spoken = p("La sigla ACME, non acme, e la voce Kokoro.")
    step("dizionario: sostituisce le parole intere", spoken == "La sigla a ci emme e, non acme, e la voce Cocòro.", spoken)


# --- Grillo intero --------------------------------------------------------------------------------

def check_whole() -> None:
    from grillo import channel, supervisor

    sup = supervisor.Supervisor(processes=["nucleo", "assistente"])
    os.environ.update(sup.hub.environment())
    arrived: queue.Queue = queue.Queue()
    io = channel.Link("interfaccia", lambda m, d: arrived.put(m))
    threading.Thread(target=sup.run, name="supervisore", daemon=True).start()

    def wait_for(cond, seconds: float, discard: bool = True):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                m = arrived.get(timeout=0.2)
            except queue.Empty:
                continue
            if cond(m):
                return m
        return None

    def linked() -> set:
        return {f.who for f in sup.children.values() if f.connected}

    t0 = time.monotonic()
    while linked() != {"nucleo", "assistente"} and time.monotonic() - t0 < 60:
        time.sleep(0.2)
    step("intero: nucleo e assistente sul canale", linked() == {"nucleo", "assistente"},
          f"{time.monotonic() - t0:.1f} s")

    r = io.ask({"t": "contesto?", "a": "nucleo"}, wait=5)
    step("intero: il nucleo dice dove si è", r is not None and "finestra" in r, str(r)[:120] if r else "")

    m = wait_for(lambda m: m.get("t") == "stato" and m.get("s") == "idle", 120)
    step("intero: l'assistente è pronto", m is not None)
    io.send({"t": "typed", "a": "assistente", "msg": "Rispondi solo con la parola: pronto."})
    t0 = time.monotonic()
    answer = wait_for(lambda m: m.get("t") == "testo" and m.get("ruolo") == "grillo", 90)
    step("intero: l'assistente risponde", answer is not None,
          f"{(answer or {}).get('msg', '')[:60]!r} in {time.monotonic() - t0:.1f} s")
    end = wait_for(lambda m: m.get("t") == "stato" and m.get("s") == "idle", 60)
    step("intero: la risposta detta dal nucleo finisce", end is not None)

    io.send({"t": "typed", "a": "assistente",
              "msg": "Usa lo strumento run_powershell per eseguire il comando Get-Date. Non usare altri strumenti."})
    confirm = wait_for(lambda m: m.get("t") == "conferma", 120)
    step("intero: l'azione rischiosa chiede conferma", confirm is not None, (confirm or {}).get("testo", "")[:80])
    if confirm:
        io.send({"t": "confirm", "a": "assistente", "v": False, "src": "overlay"})
        canceled = wait_for(lambda m: m.get("t") == "stato" and m.get("msg") == "Annullato", 20)
        step("intero: «no» dall'interfaccia annulla", canceled is not None)
    wait_for(lambda m: m.get("t") == "stato" and m.get("s") == "idle", 120)

    for who in ("assistente", "nucleo"):
        f = sup.children[who]
        old_value = f.process.pid
        t0 = time.monotonic()
        f.process.kill()
        while (f.process is None or f.process.pid == old_value) and time.monotonic() - t0 < 10:
            time.sleep(0.05)
        restarting = time.monotonic() - t0
        while who not in linked() and time.monotonic() - t0 < 60:
            time.sleep(0.1)
        step(f"intero: {who} caduto torna entro 3 s", restarting < 3 and who in linked(),
              f"riavviato in {restarting:.1f} s, sul canale in {time.monotonic() - t0:.1f} s")
    alive = [f.process for f in sup.children.values() if f.process]
    t0 = time.monotonic()
    sup.exit.set()
    while any(p.poll() is None for p in alive) and time.monotonic() - t0 < 8:
        time.sleep(0.1)
    step("intero: all'uscita si chiudono tutti", all(p.poll() is not None for p in alive),
          f"{time.monotonic() - t0:.1f} s")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--intero", action="store_true", help="anche Grillo intero, con il modello", dest='whole')
    p.add_argument("--esito", metavar="FILE", help="scrive in FILE l'esito per passo", dest='outcome')
    a = p.parse_args()
    try:
        import logging

        logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s: %(message)s")
        check_channel()
        check_voice()
        check_resample()
        check_confirm()
        check_keys_labels_backspace()
        check_route_dictionary()
        if a.whole:
            check_whole()
        print(f"\n{sum(e['ok'] for e in outcomes)} su {len(outcomes)}", flush=True)
    except BaseException as e:
        code = outcome.write(a.outcome, "unica", outcome.unique_names(outcomes), outcome.reason(e))
        if isinstance(e, SystemExit) and e.code in (None, 0):  # finita a metà: non è riuscita
            os._exit(code)
        raise
    os._exit(outcome.write(a.outcome, "unica", outcome.unique_names(outcomes)))


if __name__ == "__main__":
    main()
