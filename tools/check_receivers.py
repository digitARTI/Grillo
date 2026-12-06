# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prova dal vivo dei ricevitori: quello che le applicazioni dicono a NVDA e a JAWS arriva a Grillo?

    .venv\\Scripts\\python tools\\check_receivers.py            muto: controlla che cosa direbbe
    .venv\\Scripts\\python tools\\check_receivers.py --suona    con la voce vera
    ... --client DLL     la nvdaControllerClient a 64 bit da usare (se no, la variabile GRILLO_CLIENT_NVDA):
                         si scarica da NV Access, pacchetto «controller client»
    ... --esito FILE     in più scrive l'esito per passo in FILE (JSON)

Avvia un lettore vero e gli parla da un altro processo come farebbe un'applicazione: con la vera
libreria client di NVDA e con FreedomSci.JawsApi chiamato per nome (come Sonarpad). Non manda
tasti e, senza --suona, non fa rumore. Non va lanciata con NVDA o JAWS aperti, né con Grillo
aperto: i ricevitori si farebbero da parte, o il lettore non partirebbe.
"""

import argparse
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
    outcome.remove_old(sys.argv[1:])  # prima di ciò che può rompersi: un esito vecchio non deve restare

# L'applicazione finta. Argomenti: la DLL client di NVDA, poi una mossa per volta:
#   n:TESTO  speakText a NVDA      j:TESTO  SayString a JAWS      t  testIfRunning      J  solo Dispatch di JAWS
# Stampa una riga per mossa: quello che il lettore ha risposto, e per JAWS i secondi impiegati.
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
    faulthandler.dump_traceback_later(180, exit=True)  # se si pianta dice dove, invece di restare appesa
    from grillo import receivers
    from grillo.dictionary import Pronunciation
    from grillo.reader import Reader
    from grillo.speech import Speaker

    client = args.client or os.environ.get("GRILLO_CLIENT_NVDA") or ""
    if not os.path.exists(client):
        sys.exit("Manca la libreria client di NVDA: indicala con --client o con GRILLO_CLIENT_NVDA")
    open_ones = receivers.open_processes() & {"nvda.exe", "jfw.exe"}
    if open_ones:
        sys.exit(f"È aperto {', '.join(sorted(open_ones))}: i ricevitori si farebbero da parte. Chiudilo e riprova.")

    def app(*moves: str) -> list[str]:
        done = subprocess.run([sys.executable, "-c", APP, client, *moves], capture_output=True, text=True, timeout=60)
        return done.stdout.split("\n")[:-1]

    voice = Speaker(mute=not args.play)
    voice.pronunciation = Pronunciation([])  # le frasi attese sono quelle scritte: niente parole inglesi riscritte
    reader = Reader(voice=voice)
    voice = reader.voice
    try:
        if not reader.ready_flag():
            sys.exit("Il lettore non è partito")
        end = time.monotonic() + 5
        while reader.receivers.active_ones() != {"nvda", "jaws"} and time.monotonic() < end:
            time.sleep(0.05)

        def spoken_by(n: int) -> list[str]:
            voice.wait_for(30)
            time.sleep(0.2)   # l'ultima frase può essere ancora nella coda del lettore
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
        app("j:", "n:doppio canale", "j:      doppio canale")   # il primo j: apre JAWS prima, così le due chiamate sono vicine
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

        # Un'app che legge un testo lo manda un paragrafo per volta, tutto subito: non se ne perde.
        paragraphs = [f"n:paragrafo numero {i}: " + "parole di un articolo da leggere, " * 15 for i in range(6)]
        app(*paragraphs)
        time.sleep(0.5)
        passed = sum(1 for line in open(LOG, encoding="utf-8") if "Detto da un'app" in line and "paragrafo" in line)
        voice.silence()            # non serve ascoltarli tutti
        stopped = time.perf_counter() + 1.0
        while voice.speak() and time.perf_counter() < stopped:
            time.sleep(0.01)
        step("Articolo a paragrafi: passa tutto", passed == 6 and all(len(p) > 450 for p in paragraphs),
              [f"passati {passed} su 6"])

        n = len(voice.spoken)
        burst = [f"n:raffica numero {i}, una frase abbastanza lunga da durare qualche secondo quando viene detta"
                   for i in range(50)]
        one_message = len(burst[0]) / receivers.CHARS_PER_SECOND   # l'ultimo accettato può sforare di tanto
        app(*burst)
        time.sleep(0.5)
        waiting = reader._backlog.seconds(time.perf_counter())
        t = time.perf_counter()
        voice.silence()            # quello che fa un tasto dell'utente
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
    print(f"\n{correct_total}/{len(steps)} passi giusti.")


LOG = os.path.join(os.environ.get("TEMP", "."), "prova_ricevitori.log")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    parser.add_argument("--suona", action="store_true", help="con la voce vera invece che muto", dest='play')
    parser.add_argument("--client", metavar="DLL", help="la nvdaControllerClient a 64 bit da usare")
    parser.add_argument("--esito", metavar="FILE", help="scrive in FILE l'esito per passo", dest='outcome')
    args = parser.parse_args()
    # Il diario del lettore su file: la prova della raffica conta lì quanti messaggi sono passati.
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
