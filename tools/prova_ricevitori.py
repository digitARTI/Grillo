# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prova dal vivo dei ricevitori: quello che le applicazioni dicono a NVDA e a JAWS arriva a Grillo?

    .venv\\Scripts\\python tools\\prova_ricevitori.py            muto: controlla che cosa direbbe
    .venv\\Scripts\\python tools\\prova_ricevitori.py --suona    con la voce vera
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

import esito  # noqa: E402

if __name__ == "__main__":
    esito.togli_vecchio(sys.argv[1:])  # prima di ciò che può rompersi: un esito vecchio non deve restare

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


def prova(args: argparse.Namespace, passi: list[dict]) -> None:
    logging.basicConfig(level=logging.WARNING)
    faulthandler.dump_traceback_later(180, exit=True)  # se si pianta dice dove, invece di restare appesa
    from grillo import ricevitori
    from grillo.dizionario import Pronuncia
    from grillo.lettore import Lettore
    from grillo.parlato import Voce

    client = args.client or os.environ.get("GRILLO_CLIENT_NVDA") or ""
    if not os.path.exists(client):
        sys.exit("Manca la libreria client di NVDA: indicala con --client o con GRILLO_CLIENT_NVDA")
    aperti = ricevitori.processi_aperti() & {"nvda.exe", "jfw.exe"}
    if aperti:
        sys.exit(f"È aperto {', '.join(sorted(aperti))}: i ricevitori si farebbero da parte. Chiudilo e riprova.")

    def app(*mosse: str) -> list[str]:
        fatto = subprocess.run([sys.executable, "-c", APP, client, *mosse], capture_output=True, text=True, timeout=60)
        return fatto.stdout.split("\n")[:-1]

    voce = Voce(muta=not args.suona)
    voce.pronuncia = Pronuncia([])  # le frasi attese sono quelle scritte: niente parole inglesi riscritte
    lettore = Lettore(voce=voce)
    voce = lettore.voce
    try:
        if not lettore.pronto():
            sys.exit("Il lettore non è partito")
        fine = time.monotonic() + 5
        while lettore.ricevitori.attivi() != {"nvda", "jaws"} and time.monotonic() < fine:
            time.sleep(0.05)

        def detto_da(n: int) -> list[str]:
            voce.aspetta(30)
            time.sleep(0.2)   # l'ultima frase può essere ancora nella coda del lettore
            voce.aspetta(30)
            return list(voce.detto)[n:]

        def passo(nome: str, ok: bool, detto) -> None:
            passi.append({"nome": nome, "ok": bool(ok), "detto": " | ".join(map(str, detto))[:400]})
            print(f"  {'ok ' if ok else 'NO '} {nome:34s} {' | '.join(map(str, detto))[:110]}")

        passo("Ricevitori accesi", lettore.ricevitori.attivi() == {"nvda", "jaws"}, sorted(lettore.ricevitori.attivi()))
        passo("NVDA risponde", app("t") == ["0"], app("t"))

        n = len(voce.detto)
        risposte = app("n:prova nvda uno")
        detto = detto_da(n)
        passo("NVDA speakText", risposte == ["0"] and detto == ["prova nvda uno"], risposte + detto)

        n = len(voce.detto)
        risposte = app("j:      prova jaws uno")
        detto = detto_da(n)
        passo("JAWS SayString", risposte == ["True"] and detto == ["prova jaws uno"], risposte + detto)

        n = len(voce.detto)
        app("j:", "n:doppio canale", "j:      doppio canale")   # il primo j: apre JAWS prima, così le due chiamate sono vicine
        detto = detto_da(n)
        passo("Doppione fra i canali: 1 volta", detto == ["doppio canale"], detto)

        n = len(voce.detto)
        app("n:ripetuto", "n:ripetuto")
        detto = detto_da(n)
        passo("Stesso canale ripetuto: 2 volte", detto == ["ripetuto", "ripetuto"], detto)

        n = len(voce.detto)
        risposte = app("j:", "j:   ")
        detto = detto_da(n)
        passo("Vuoto: vero e non si dice", risposte == ["True", "True"] and not detto, risposte + detto)

        n, generazione = len(voce.detto), voce._gen
        lunga = "questa frase lunga del lettore deve arrivare fino in fondo senza essere tagliata da nessuno"
        voce.di(lunga, interrompi=False)
        app("n:arrivo dopo")
        detto = detto_da(n)
        passo("Non interrompe", detto == [lunga, "arrivo dopo"] and voce._gen == generazione, detto)

        # Un'app che legge un testo lo manda un paragrafo per volta, tutto subito: non se ne perde.
        paragrafi = [f"n:paragrafo numero {i}: " + "parole di un articolo da leggere, " * 15 for i in range(6)]
        app(*paragrafi)
        time.sleep(0.5)
        passati = sum(1 for riga in open(DIARIO, encoding="utf-8") if "Detto da un'app" in riga and "paragrafo" in riga)
        voce.taci()            # non serve ascoltarli tutti
        fermo = time.perf_counter() + 1.0
        while voce.parla() and time.perf_counter() < fermo:
            time.sleep(0.01)
        passo("Articolo a paragrafi: passa tutto", passati == 6 and all(len(p) > 450 for p in paragrafi),
              [f"passati {passati} su 6"])

        n = len(voce.detto)
        raffica = [f"n:raffica numero {i}, una frase abbastanza lunga da durare qualche secondo quando viene detta"
                   for i in range(50)]
        un_messaggio = len(raffica[0]) / ricevitori.CAR_AL_SECONDO   # l'ultimo accettato può sforare di tanto
        app(*raffica)
        time.sleep(0.5)
        in_attesa = lettore._arretrato.secondi(time.perf_counter())
        t = time.perf_counter()
        voce.taci()            # quello che fa un tasto dell'utente
        fermo = time.perf_counter() + 1.0
        while voce.parla() and time.perf_counter() < fermo:
            time.sleep(0.01)
        tace_in = time.perf_counter() - t
        time.sleep(0.3)
        accodati = sum(1 for riga in open(DIARIO, encoding="utf-8") if "Detto da un'app" in riga and "raffica" in riga)
        passo("Raffica: limitata, un tasto la ferma",
              0 < accodati < 50 and in_attesa <= ricevitori.ATTESA + un_messaggio + 1 and not voce.parla() and tace_in < 1.0,
              [f"accodati {accodati} su 50", f"voce in attesa {in_attesa:.0f} s", f"tace in {tace_in * 1000:.0f} ms"])

        vuole = lettore.ricevitori._vuole
        lettore.ricevitori._vuole = lambda canale: canale != "nvda"   # come spegnere l'impostazione
        time.sleep(1.5)
        spento = app("t")
        lettore.ricevitori._vuole = vuole
        time.sleep(1.5)
        riacceso = app("t")
        passo("Impostazione spenta e riaccesa", spento != ["0"] and riacceso == ["0"], spento + riacceso)

        lettore.ricevitori.chiudi()
        risposte = app("t", "J")
        jaws = risposte[1].split() if len(risposte) > 1 else []
        passo("Lettore chiuso: niente appeso",
              risposte[0] != "0" and jaws[:1] == ["ERRORE"] and float(jaws[-1]) < 2.0, risposte)
    finally:
        lettore.ricevitori.chiudi()
        lettore.tasti.chiudi()
    giusti = sum(p["ok"] for p in passi)
    print(f"\n{giusti}/{len(passi)} passi giusti.")


DIARIO = os.path.join(os.environ.get("TEMP", "."), "prova_ricevitori.log")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    parser.add_argument("--suona", action="store_true", help="con la voce vera invece che muto")
    parser.add_argument("--client", metavar="DLL", help="la nvdaControllerClient a 64 bit da usare")
    parser.add_argument("--esito", metavar="FILE", help="scrive in FILE l'esito per passo")
    args = parser.parse_args()
    # Il diario del lettore su file: la prova della raffica conta lì quanti messaggi sono passati.
    gestore = logging.FileHandler(DIARIO, mode="w", encoding="utf-8")
    logging.getLogger("grillo.lettore").addHandler(gestore)
    logging.getLogger("grillo.lettore").setLevel(logging.INFO)
    logging.getLogger("grillo.lettore").propagate = False   # sullo schermo restano solo i passi
    passi: list[dict] = []
    try:
        prova(args, passi)
    except BaseException as e:
        codice = esito.scrivi(args.esito, "ricevitori", esito.nomi_unici(passi), esito.motivo(e))
        if isinstance(e, SystemExit) and e.code in (None, 0):
            sys.exit(codice)
        raise
    sys.exit(esito.scrivi(args.esito, "ricevitori", esito.nomi_unici(passi)))


if __name__ == "__main__":
    main()
