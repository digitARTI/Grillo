# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the single application (phases 2-6 of the plan): without real keys and with the voice muted.

    .venv\\Scripts\\python tools\\check_unified.py            channel, voice, spoken commands, dictionary
    .venv\\Scripts\\python tools\\check_unified.py --whole   plus the whole Grillo: real supervisor,
                                                          core and assistant (the model: 2-3
                                                          questions), this test does the interface

With --outcome FILE it also writes the outcome per step (JSON).

With --whole the core puts the keyboard hook (Grillo key: only Ins, to disturb little) and
the voice stays muted (GRILLO_MUTE=1). The settings are in a temporary folder.
"""

import argparse

from cliflags import add_flag
import os
import queue
import shutil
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
    outcome.remove_old(sys.argv[1:])  # before anything that can break: an old outcome must not stay

TMP: Path | None = None


def prepare() -> None:
    """The temporary folder and the environment: only when the test runs, never at import (the tests of the flags
    import this file, and must leave no folder and no variable behind)."""
    global TMP
    os.environ["GRILLO_LANGUAGE"] = "it"   # the sentences checked here are the Italian ones
    TMP = Path(tempfile.mkdtemp(prefix="grillo-unica-"))
    os.environ["GRILLO_SETTINGS"] = str(TMP / "settings.json")
    os.environ["GRILLO_POLICIES"] = "none"
    os.environ["GRILLO_MUTE"] = "1"
    (TMP / "settings.json").write_text('{"version": 2, "values": {"keyboard.grillo_key": "insert", '
                                       '"general.first_start_done": true}}', encoding="utf-8")


import numpy as np  # noqa: E402

outcomes: list[dict] = []
not_tried: list[str] = []


def step(name: str, ok, detail_text: str = "") -> None:
    outcomes.append({"nome": name, "ok": bool(ok), "detto": str(detail_text)})
    print(f"{'ok' if ok else 'NO'}  {name}" + (f"  [{detail_text}]" if detail_text else ""), flush=True)


def skip(name: str, why: str) -> None:
    """A step that needs something this PC does not have: said, and left out of the outcome."""
    not_tried.append(name)
    print(f"--  {name}  [not tried: {why}]", flush=True)


# --- canale ---------------------------------------------------------------------------------------

def check_channel() -> None:
    from grillo import channel

    arrived: queue.Queue = queue.Queue()
    hub = channel.Hub(lambda since, msg, data: arrived.put((since, msg)))
    os.environ.update(hub.environment())
    to_core: queue.Queue = queue.Queue()
    core = channel.Link("nucleo", lambda m, d: to_core.put((m, d)))
    step("channel: the key does not stay in the environment", channel.ENVIRONMENT not in os.environ)
    os.environ.update(hub.environment())   # every Link takes it out: here both are in the same process
    assistant_q: queue.Queue = queue.Queue()
    assistant = channel.Link("assistente", lambda m, d: assistant_q.put((m, d)))
    linked = {arrived.get(timeout=3)[0], arrived.get(timeout=3)[0]}
    step("channel: the children connect", linked == {"nucleo", "assistente"})

    audio = np.arange(48000, dtype=np.int16)
    assistant.send({"t": "parla_audio", "a": "nucleo", "id": 7, "hz": 24000}, audio.tobytes())
    m, d = to_core.get(timeout=3)
    step("channel: message with the audio forwarded", m["t"] == "parla_audio" and m["da"] == "assistente"
          and np.array_equal(np.frombuffer(d, np.int16), audio), f"{len(d)} bytes")

    def respond():
        m, _ = to_core.get(timeout=3)
        core.reply(m, **{"finestra": "Prova", "focus": "Invia, pulsante"})

    threading.Thread(target=respond, daemon=True).start()
    t0 = time.perf_counter()
    r = assistant.ask({"t": "contesto?", "a": "nucleo"}, wait=3)
    step("channel: question and answer", r and r.get("focus") == "Invia, pulsante",
          f"{(time.perf_counter() - t0) * 1000:.1f} ms")
    t0 = time.perf_counter()
    r = assistant.ask({"t": "scansati", "a": "interfaccia"}, wait=3)
    step("channel: a question to someone who is not there returns at once", r is None and time.perf_counter() - t0 < 1,
          f"{(time.perf_counter() - t0) * 1000:.0f} ms")

    assistant.send({"t": "stato?", "a": "supervisore"})
    since, m = arrived.get(timeout=3)
    step("channel: messages to the supervisor reach it", since == "assistente" and m["t"] == "stato?")

    try:
        from multiprocessing.connection import Client

        Client(hub.address, "AF_PIPE", authkey=b"x" * 32)
        refused = False
    except Exception:
        refused = True
    step("channel: whoever has no key does not get in", refused)

    n = 2000
    t0 = time.perf_counter()
    for i in range(n):
        assistant.send({"t": "livello", "a": "nucleo", "v": i})
    last = None
    while last is None or last["v"] != n - 1:
        last = to_core.get(timeout=5)[0]
    dt = time.perf_counter() - t0
    step("channel: 2000 messages in order", last["v"] == n - 1, f"{dt * 1e6 / n:.0f} µs per message")
    core.close()
    assistant.close()


# --- two-channel voice ----------------------------------------------------------------------------

def check_voice() -> None:
    from grillo.speech import Speaker

    spoken_texts: queue.Queue = queue.Queue()
    v = Speaker(mute=True)
    v.on_spoken = lambda n, outcome: spoken_texts.put((n, outcome))
    step("voice: ready", v._ready.wait(30), v.engine)
    hz = 24000
    t = np.arange(hz * 2) / hz  # two seconds of "answer"
    answer = (np.sin(2 * np.pi * 220 * t) * 8000).astype(np.int16)
    v.play_assistant(1, answer, hz)
    time.sleep(0.3)
    v.say("Invia, pulsante", interrupt=True)  # a focus while the assistant talks: the reading moves ahead
    v.wait_for(5)
    still = v.assistant_speaks()
    step("voice: the reading goes first and the answer waits", still and list(v.spoken)[-1] == "Invia, pulsante")
    n, outcome = spoken_texts.get(timeout=6)
    step("voice: then the answer finishes", (n, outcome) == (1, "finito"))

    v.play_assistant(2, answer, hz)
    time.sleep(0.2)
    v.silence()  # un tasto dell'utente
    n, outcome = spoken_texts.get(timeout=3)
    step("voice: a key silences the answer too", (n, outcome) == (2, "interrotto") and not v.assistant_speaks())

    v.say_assistant("Questa è la risposta detta con la voce del lettore.", 3)
    n, outcome = spoken_texts.get(timeout=15)
    step("voice: the reader's voice says the answer", (n, outcome) == (3, "finito"))

    name = "voice: short sentences ready in advance"
    if v.engine == "piper":
        v.prepare(["a", "b", "punto"])
        t0 = time.monotonic()
        while sum(1 for k in v._cache if k[1] == v.speed) < 3 and time.monotonic() - t0 < 12:
            time.sleep(0.1)
        v.say("punto")
        v.wait_for(3)
        ready = sum(1 for k in v._cache if k[1] == v.speed)
        step(name, ready >= 3, f"{ready} ready, «punto» in {(v.measures[-1][1] if v.measures else 0):.0f} ms")
    else:
        skip(name, f"the engine is «{v.engine}», not piper")
    v.sound("ascolto")
    step("voice: short sound", v.play())


def check_confirm() -> None:
    """The core's spoken confirmation, without the hook: the Reader for the tests, with fakes around it."""
    from grillo.reader import Reader
    from grillo.keys import VK

    class Fake:
        def __init__(self):
            self.spoken_texts, self.sent, self.capture = [], [], None

        def say(self, text, **_):
            self.spoken_texts.append(text)

        def send(self, msg):
            self.sent.append(msg)

        def message(self, text, *_, **__):   # the braille bar
            self.on_bar = text

        def close_message(self):
            self.on_bar = ""

    l = Reader.for_tests(Fake())
    l.keys = l.channel = l.braille = l.voice
    l._ask_confirm("Invio la mail a Mario")
    t = l._confirm_asked
    step("confirmation: the question is said at once and the keys go to the reader",
          "Invio la mail a Mario" in l.voice.spoken_texts[-1] and l.keys.capture is not None)
    step("confirmation: the question is on the braille bar too", "Invio la mail a Mario" in l.braille.on_bar)
    l._confirm_key(VK["s"], t + 0.1)
    step("confirmation: a key pressed before hearing the question does not count", not l.channel.sent)
    l._confirm_key(VK["x"], t + 1)
    step("confirmation: another key repeats how to answer", "Premi S" in l.voice.spoken_texts[-1] and not l.channel.sent)
    l._confirm_key(VK["s"], t + 1.2)
    step("confirmation: S confirms and frees the keyboard", l.channel.sent[-1] == {"t": "confirm", "a": "assistente",
          "v": True, "src": "nucleo"} and l.keys.capture is None and l.braille.on_bar == "")
    l._ask_confirm("Elimino il file")
    l._confirm_key(VK["esc"], l._confirm_asked + 1)
    step("confirmation: Esc cancels", l.channel.sent[-1]["v"] is False)


def check_keys_labels_backspace() -> None:
    from grillo import commands, reader
    from grillo.labels import Labels, signature
    from grillo.keys import VK

    base = commands.active_ones({})
    step("keys: without choices the basic ones apply", base == commands.COMMANDS)
    k = (False, False, VK["k"])
    new_ones = commands.active_ones({"read_title": k, "read_time": None})
    old_t = (False, False, VK["t"])
    step("keys: one command changes key and one is left without",
          new_ones.get(k, ("",))[0] == "read_title" and old_t not in new_ones
          and not any(m == "read_time" for m, _, _ in new_ones.values())
          and new_ones[k][1] == "K", f"{new_ones.get(k)}")
    stolen = commands.active_ones({"read_title": (False, False, VK["b"])})
    step("keys: a key taken from another command wins", stolen[(False, False, VK["b"])][0] == "read_title")
    f = TMP / "keys.json"
    commands.save_custom({"read_title": k, "read_time": None}, f)
    step("keys: they are saved and reread", commands.custom(f) == {"read_title": k, "read_time": None})
    step("keys: names aloud", commands.key_name((True, True, VK["su"])) == "Control più Maiuscolo più freccia su")

    e = Labels(TMP / "labels.json")
    d = {"pid": os.getpid(), "tipo": 50000, "id_auto": "btnAllega", "nome": "", "rect": (10, 10, 16, 16)}
    e.set(d, "Allega")
    e2 = Labels(TMP / "labels.json")
    step("labels: saved and recognized by AutomationId", e2.name(d) == "Allega"
          and e2.name({**d, "id_auto": "altro"}) == "", signature(d) or "")
    old_cells = reader.LABELS.voices
    reader.LABELS.voices = e2.voices
    step("labels: the reader says the learned name", reader.phrase(d) == "Allega, pulsante", reader.phrase(d))
    reader.LABELS.voices = old_cells
    e.set(d, "")
    step("labels: an empty name removes the label", Labels(TMP / "labels.json").name(d) == "")

    c = reader._deleted
    step("backspace: the character removed from the line is recognized",
          c(("ciao mondo", 5), ("ciaomondo", 4)) == " " and c(("abc", 3), ("ab", 2)) == "c")
    step("backspace: if the line does not add up, stay silent",
          c(("ciao", 4), ("cia", 2)) is None and c(None, ("x", 0)) is None and c(("ciao", 0), ("ciao", 0)) is None)


def check_resample() -> None:
    from grillo.speech import _resample

    pcm = (np.random.default_rng(0).standard_normal(24000 * 4) * 3000).astype(np.int16)  # 4 s of Kokoro
    t0 = time.perf_counter()
    for _ in range(5):
        _resample(pcm, 24000, 48000)
    ms = (time.perf_counter() - t0) * 1000 / 5
    step("voice: Kokoro audio is brought to 48 kHz in a few ms", ms < 50, f"{ms:.1f} ms for 4 s of voice")


def check_route_dictionary() -> None:
    from grillo import route
    from grillo.dictionary import Pronunciation

    cases = {"Leggi il titolo.": "read_title", "Grillo, dove sono?": "where_am_i", "che ore sono": "read_time",
            "Che ore sono a New York?": None, "riassumi la pagina per favore": "summarize",
            "apri il blocco note": None, "ripeti": "repeat_answer"}
    wrong_cases = {f: route.command(f) for f, expected in cases.items() if route.command(f) != expected}
    step("spoken commands: the grammar is strict", not wrong_cases, str(wrong_cases) if wrong_cases else f"{len(cases)} sentences")
    name = "spoken commands: the classifier understands paraphrases and leaves the rest to the brain"
    model = route.folder() / "onnx" / route.MODEL_FILE
    if model.exists():
        t0 = time.perf_counter()
        route.prepare(wait=True)
        loaded = time.perf_counter() - t0
        cases = {"mi leggi il titolo per favore": "read_title", "parla un po' più veloce": "faster",
                "che ore sono a Tokyo": None, "rallenta il video": None,
                "fammi un riassunto della riunione di ieri": None, "seleziona tutto il testo": None}
        t0 = time.perf_counter()
        wrong_cases = {f: route.command(f) for f, expected in cases.items() if route.command(f) != expected}
        ms = (time.perf_counter() - t0) * 1000 / (2 * len(cases))
        step(name, not wrong_cases,
              str(wrong_cases) if wrong_cases else f"loaded in {loaded:.1f} s, {ms:.1f} ms per sentence")
        route._classifier = None
    else:  # since 0.2.8 the package has no models
        skip(name, f"classifier model missing: {model} (tools/download_models.py)")
    p = Pronunciation([{"written": "ACME", "spoken": "a ci emme e", "match_case": True},
                   {"written": "kokoro", "spoken": "Cocòro", "match_case": False}])
    spoken = p("La sigla ACME, non acme, e la voce Kokoro.")
    step("dictionary: replaces whole words", spoken == "La sigla a ci emme e, non acme, e la voce Cocòro.", spoken)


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
    step("whole: core and assistant on the channel", linked() == {"nucleo", "assistente"},
          f"{time.monotonic() - t0:.1f} s")

    r = io.ask({"t": "contesto?", "a": "nucleo"}, wait=5)
    step("whole: the core says where we are", r is not None and "finestra" in r, str(r)[:120] if r else "")

    m = wait_for(lambda m: m.get("t") == "stato" and m.get("s") == "idle", 120)
    step("whole: the assistant is ready", m is not None)
    io.send({"t": "typed", "a": "assistente", "msg": "Rispondi solo con la parola: pronto."})
    t0 = time.monotonic()
    answer = wait_for(lambda m: m.get("t") == "testo" and m.get("ruolo") == "grillo", 90)
    step("whole: the assistant answers", answer is not None,
          f"{(answer or {}).get('msg', '')[:60]!r} in {time.monotonic() - t0:.1f} s")
    end = wait_for(lambda m: m.get("t") == "stato" and m.get("s") == "idle", 60)
    step("whole: the answer spoken by the core finishes", end is not None)

    io.send({"t": "typed", "a": "assistente",
              "msg": "Usa lo strumento run_powershell per eseguire il comando Get-Date. Non usare altri strumenti."})
    confirm = wait_for(lambda m: m.get("t") == "conferma", 120)
    step("whole: the risky action asks for confirmation", confirm is not None, (confirm or {}).get("testo", "")[:80])
    if confirm:
        io.send({"t": "confirm", "a": "assistente", "v": False, "src": "overlay"})
        canceled = wait_for(lambda m: m.get("t") == "stato" and m.get("msg") == "Annullato", 20)
        step("whole: «no» from the interface cancels", canceled is not None)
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
        step(f"whole: {who} that crashed comes back within 3 s", restarting < 3 and who in linked(),
              f"restarted in {restarting:.1f} s, on the channel in {time.monotonic() - t0:.1f} s")
    alive = [f.process for f in sup.children.values() if f.process]
    t0 = time.monotonic()
    sup.exit.set()
    while any(p.poll() is None for p in alive) and time.monotonic() - t0 < 8:
        time.sleep(0.1)
    step("whole: on exit everything closes", all(p.poll() is not None for p in alive),
          f"{time.monotonic() - t0:.1f} s")


def tidy() -> None:
    """Takes away the temporary folder of prepare(): every run of the tests made one, and none was ever removed."""
    if TMP is not None:
        shutil.rmtree(TMP, ignore_errors=True)  # a file still held by a process that did not close stays: never an error


def main() -> None:
    p = argparse.ArgumentParser()
    add_flag(p, "--whole", "--intero", action="store_true", help="also the whole Grillo, with the model", dest='whole')
    add_flag(p, "--outcome", "--esito", metavar="FILE", help="write the outcome per step to FILE", dest='outcome')
    a = p.parse_args()
    try:
        prepare()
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
        print(f"\n{sum(e['ok'] for e in outcomes)} of {len(outcomes)}"
              + (f", {len(not_tried)} not tried" if not_tried else ""), flush=True)
    except BaseException as e:
        code = outcome.write(a.outcome, "unica", outcome.unique_names(outcomes), outcome.reason(e))
        tidy()
        if isinstance(e, SystemExit) and e.code in (None, 0):  # ended halfway: it did not succeed
            os._exit(code)
        raise
    code = outcome.write(a.outcome, "unica", outcome.unique_names(outcomes))
    tidy()
    os._exit(code)


if __name__ == "__main__":
    if sys.platform != "win32":
        sys.exit("Windows only")
    main()
