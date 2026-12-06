# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Live test of the receivers: does what the applications say to NVDA and JAWS reach Grillo?

    .venv\\Scripts\\python tools\\check_receivers.py            mute: checks what it would say
    .venv\\Scripts\\python tools\\check_receivers.py --play    with the real voice
    ... --client DLL     the 64-bit nvdaControllerClient to use (otherwise, the GRILLO_CLIENT_NVDA variable):
                         download it from NV Access, «controller client» package
    ... --outcome FILE     also writes the outcome per step to FILE (JSON)

Starts a real reader and talks to it from another process the way an application would: with the real
NVDA client library and with FreedomSci.JawsApi called by name (like Sonarpad). It sends no
keys and, without --play, makes no noise. It must not be launched with NVDA or JAWS open, nor with Grillo
open: the receivers would step aside, or the reader would not start.
"""

import argparse

from cliflags import add_flag
import faulthandler
import logging
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

import outcome  # noqa: E402

if __name__ == "__main__":
    outcome.remove_old(sys.argv[1:])  # before anything that can break: an old outcome must not stay

# The fake application. Arguments: the NVDA client DLL, then one move at a time:
#   n:TEXT  speakText to NVDA      j:TEXT  SayString to JAWS      t  testIfRunning      J  only JAWS's Dispatch
# Prints one line per move: what the reader answered, and for JAWS the seconds taken.
APP = r'''
import ctypes, sys, time
nvda = jaws = None
for mossa in sys.argv[2:]:
    tipo, _, testo = mossa.partition(":")
    try:
        if tipo in "nt":
            if nvda is None:
                nvda = ctypes.WinDLL(sys.argv[1])
                nvda.nvdaController_speakText.argtypes = [ctypes.c_wchar_p]
            print(nvda.nvdaController_speakText(testo) if tipo == "n" else nvda.nvdaController_testIfRunning(), flush=True)
        else:
            t = time.perf_counter()
            try:
                if jaws is None:
                    import win32com.client.dynamic
                    jaws = win32com.client.dynamic.Dispatch("FreedomSci.JawsApi")
                print(jaws.SayString(testo, False) if tipo == "j" else "c'e'", flush=True)
            except Exception as e:
                print("ERRORE", type(e).__name__, round(time.perf_counter() - t, 2), flush=True)
    except Exception as e:
        print("ERRORE", type(e).__name__, flush=True)
'''


def trial(args: argparse.Namespace, steps: list[dict]) -> None:
    logging.basicConfig(level=logging.WARNING)
    faulthandler.dump_traceback_later(180, exit=True)  # if it hangs it says where, instead of staying stuck
    from grillo import receivers
    from grillo.dictionary import Pronunciation
    from grillo.reader import Reader
    from grillo.speech import Speaker

    client = args.client or os.environ.get("GRILLO_CLIENT_NVDA") or ""
    if not os.path.exists(client):
        sys.exit("The NVDA client library is missing: give it with --client or GRILLO_CLIENT_NVDA")
    open_ones = receivers.open_processes() & {"nvda.exe", "jfw.exe"}
    if open_ones:
        sys.exit(f"{', '.join(sorted(open_ones))} is open: the receivers would step aside. Close it and try again.")

    def app(*moves: str) -> list[str]:
        done = subprocess.run([sys.executable, "-c", APP, client, *moves], capture_output=True, text=True, timeout=60)
        return done.stdout.split("\n")[:-1]

    voice = Speaker(mute=not args.play)
    voice.pronunciation = Pronunciation([])  # the expected sentences are the written ones: no rewritten English words
    reader = Reader(voice=voice)
    voice = reader.voice
    try:
        if not reader.ready_flag():
            sys.exit("The reader did not start")
        end = time.monotonic() + 5
        while reader.receivers.active_ones() != {"nvda", "jaws"} and time.monotonic() < end:
            time.sleep(0.05)

        def spoken_by(n: int) -> list[str]:
            voice.wait_for(30)
            time.sleep(0.2)   # the last sentence may still be in the reader's queue
            voice.wait_for(30)
            return list(voice.spoken)[n:]

        def step(name: str, ok: bool, spoken) -> None:
            steps.append({"nome": name, "ok": bool(ok), "detto": " | ".join(map(str, spoken))[:400]})
            print(f"  {'ok ' if ok else 'NO '} {name:34s} {' | '.join(map(str, spoken))[:110]}")

        step("Ricevitori accesi", reader.receivers.active_ones() == {"nvda", "jaws"}, sorted(reader.receivers.active_ones()))
        step("NVDA risponde", app("t") == ["0"], app("t"))

        n = len(voice.spoken)
        answers = app("n:prova nvda uno")
        spoken = spoken_by(n)
        step("NVDA speakText", answers == ["0"] and spoken == ["prova nvda uno"], answers + spoken)

        n = len(voice.spoken)
        answers = app("j:      prova jaws uno")
        spoken = spoken_by(n)
        step("JAWS SayString", answers == ["True"] and spoken == ["prova jaws uno"], answers + spoken)

        n = len(voice.spoken)
        app("j:", "n:doppio canale", "j:      doppio canale")   # the first j: opens JAWS beforehand, so the two calls are close
        spoken = spoken_by(n)
        step("Doppione fra i canali: 1 volta", spoken == ["doppio canale"], spoken)

        n = len(voice.spoken)
        app("n:ripetuto", "n:ripetuto")
        spoken = spoken_by(n)
        step("Stesso canale ripetuto: 2 volte", spoken == ["ripetuto", "ripetuto"], spoken)

        n = len(voice.spoken)
        answers = app("j:", "j:   ")
        spoken = spoken_by(n)
        step("Vuoto: vero e non si dice", answers == ["True", "True"] and not spoken, answers + spoken)

        n, generation = len(voice.spoken), voice._gen
        long = "questa frase lunga del lettore deve arrivare fino in fondo senza essere tagliata da nessuno"
        voice.say(long, interrupt=False)
        app("n:arrivo dopo")
        spoken = spoken_by(n)
        step("Non interrompe", spoken == [long, "arrivo dopo"] and voice._gen == generation, spoken)

        # An app that reads a text sends it one paragraph at a time, all at once: none is lost.
        paragraphs = [f"n:paragrafo numero {i}: " + "parole di un articolo da leggere, " * 15 for i in range(6)]
        app(*paragraphs)
        time.sleep(0.5)
        passed = sum(1 for line in open(LOG, encoding="utf-8") if "Detto da un'app" in line and "paragrafo" in line)
        voice.silence()            # no need to listen to them all
        stopped = time.perf_counter() + 1.0
        while voice.speak() and time.perf_counter() < stopped:
            time.sleep(0.01)
        step("Articolo a paragrafi: passa tutto", passed == 6 and all(len(p) > 450 for p in paragraphs),
              [f"passati {passed} su 6"])

        n = len(voice.spoken)
        burst = [f"n:raffica numero {i}, una frase abbastanza lunga da durare qualche secondo quando viene detta"
                   for i in range(50)]
        one_message = len(burst[0]) / receivers.CHARS_PER_SECOND   # the last one accepted may overshoot by that much
        app(*burst)
        time.sleep(0.5)
        waiting = reader._backlog.seconds(time.perf_counter())
        t = time.perf_counter()
        voice.silence()            # what a user's key does
        stopped = time.perf_counter() + 1.0
        while voice.speak() and time.perf_counter() < stopped:
            time.sleep(0.01)
        silent_in = time.perf_counter() - t
        time.sleep(0.3)
        queued = sum(1 for line in open(LOG, encoding="utf-8") if "Detto da un'app" in line and "raffica" in line)
        step("Raffica: limitata, un tasto la ferma",
              0 < queued < 50 and waiting <= receivers.WAIT + one_message + 1 and not voice.speak() and silent_in < 1.0,
              [f"accodati {queued} su 50", f"voce in attesa {waiting:.0f} s", f"tace in {silent_in * 1000:.0f} ms"])

        wants = reader.receivers._wants
        reader.receivers._wants = lambda channel: channel != "nvda"   # come spegnere l'impostazione
        time.sleep(1.5)
        off = app("t")
        reader.receivers._wants = wants
        time.sleep(1.5)
        reenabled = app("t")
        step("Impostazione spenta e riaccesa", off != ["0"] and reenabled == ["0"], off + reenabled)

        reader.receivers.close()
        answers = app("t", "J")
        jaws = answers[1].split() if len(answers) > 1 else []
        step("Lettore chiuso: niente appeso",
              answers[0] != "0" and jaws[:1] == ["ERRORE"] and float(jaws[-1]) < 2.0, answers)
    finally:
        reader.receivers.close()
        reader.keys.close()
    correct_total = sum(p["ok"] for p in steps)
    print(f"\n{correct_total}/{len(steps)} steps right.")


LOG = os.path.join(os.environ.get("TEMP", "."), "prova_ricevitori.log")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    add_flag(parser, "--play", "--suona", action="store_true", help="with the real voice instead of muted", dest='play')
    parser.add_argument("--client", metavar="DLL", help="the 64-bit nvdaControllerClient to use")
    add_flag(parser, "--outcome", "--esito", metavar="FILE", help="write the outcome per step to FILE", dest='outcome')
    args = parser.parse_args()
    # The reader's journal on file: the burst test counts there how many messages got through.
    handler = logging.FileHandler(LOG, mode="w", encoding="utf-8")
    logging.getLogger("grillo.reader").addHandler(handler)
    logging.getLogger("grillo.reader").setLevel(logging.INFO)
    logging.getLogger("grillo.reader").propagate = False   # sullo schermo restano solo i passi
    steps: list[dict] = []
    try:
        trial(args, steps)
    except BaseException as e:
        code = outcome.write(args.outcome, "ricevitori", outcome.unique_names(steps), outcome.reason(e))
        if isinstance(e, SystemExit) and e.code in (None, 0):
            sys.exit(code)
        raise
    sys.exit(outcome.write(args.outcome, "ricevitori", outcome.unique_names(steps)))


if __name__ == "__main__":
    main()
