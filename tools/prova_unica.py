# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove dell'applicazione unica (fasi 2-6 del piano): senza tasti veri e con la voce muta.

    .venv\\Scripts\\python tools\\prova_unica.py            canale, voce, comandi detti, dizionario
    .venv\\Scripts\\python tools\\prova_unica.py --intero   in più Grillo intero: supervisore vero,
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

import esito  # noqa: E402

if __name__ == "__main__":
    esito.togli_vecchio(sys.argv[1:])  # prima di ciò che può rompersi: un esito vecchio non deve restare

TMP = Path(tempfile.mkdtemp(prefix="grillo-unica-"))
os.environ["GRILLO_IMPOSTAZIONI"] = str(TMP / "impostazioni.json")
os.environ["GRILLO_CRITERI"] = "nessuno"
os.environ["GRILLO_MUTO"] = "1"
(TMP / "impostazioni.json").write_text('{"versione": 1, "valori": {"tastiera.tasto_grillo": "ins", '
                                       '"generale.guida_fatta": true}}', encoding="utf-8")

import numpy as np  # noqa: E402

esiti: list[dict] = []


def passo(nome: str, ok, dettaglio: str = "") -> None:
    esiti.append({"nome": nome, "ok": bool(ok), "detto": str(dettaglio)})
    print(f"{'ok' if ok else 'NO'}  {nome}" + (f"  [{dettaglio}]" if dettaglio else ""), flush=True)


# --- canale ---------------------------------------------------------------------------------------

def prova_canale() -> None:
    from grillo import canale

    arrivati: queue.Queue = queue.Queue()
    centrale = canale.Centrale(lambda da, msg, dati: arrivati.put((da, msg)))
    os.environ.update(centrale.ambiente())
    al_nucleo: queue.Queue = queue.Queue()
    nucleo = canale.Collegamento("nucleo", lambda m, d: al_nucleo.put((m, d)))
    assistente_q: queue.Queue = queue.Queue()
    assistente = canale.Collegamento("assistente", lambda m, d: assistente_q.put((m, d)))
    collegati = {arrivati.get(timeout=3)[0], arrivati.get(timeout=3)[0]}
    passo("canale: i figli si collegano", collegati == {"nucleo", "assistente"})

    audio = np.arange(48000, dtype=np.int16)
    assistente.invia({"t": "parla_audio", "a": "nucleo", "id": 7, "hz": 24000}, audio.tobytes())
    m, d = al_nucleo.get(timeout=3)
    passo("canale: messaggio con l'audio inoltrato", m["t"] == "parla_audio" and m["da"] == "assistente"
          and np.array_equal(np.frombuffer(d, np.int16), audio), f"{len(d)} byte")

    def risponde():
        m, _ = al_nucleo.get(timeout=3)
        nucleo.rispondi(m, **{"finestra": "Prova", "focus": "Invia, pulsante"})

    threading.Thread(target=risponde, daemon=True).start()
    t0 = time.perf_counter()
    r = assistente.chiedi({"t": "contesto?", "a": "nucleo"}, attesa=3)
    passo("canale: domanda e risposta", r and r.get("focus") == "Invia, pulsante",
          f"{(time.perf_counter() - t0) * 1000:.1f} ms")
    t0 = time.perf_counter()
    r = assistente.chiedi({"t": "scansati", "a": "interfaccia"}, attesa=3)
    passo("canale: domanda a chi non c'è torna subito", r is None and time.perf_counter() - t0 < 1,
          f"{(time.perf_counter() - t0) * 1000:.0f} ms")

    assistente.invia({"t": "stato?", "a": "supervisore"})
    da, m = arrivati.get(timeout=3)
    passo("canale: i messaggi al supervisore arrivano a lui", da == "assistente" and m["t"] == "stato?")

    indirizzo, _ = os.environ[canale.AMBIENTE].split("|")
    try:
        from multiprocessing.connection import Client

        Client(indirizzo, "AF_PIPE", authkey=b"x" * 32)
        rifiutato = False
    except Exception:
        rifiutato = True
    passo("canale: chi non ha la chiave non entra", rifiutato)

    n = 2000
    t0 = time.perf_counter()
    for i in range(n):
        assistente.invia({"t": "livello", "a": "nucleo", "v": i})
    ultimo = None
    while ultimo is None or ultimo["v"] != n - 1:
        ultimo = al_nucleo.get(timeout=5)[0]
    dt = time.perf_counter() - t0
    passo("canale: 2000 messaggi in ordine", ultimo["v"] == n - 1, f"{dt * 1e6 / n:.0f} µs a messaggio")
    nucleo.chiudi()
    assistente.chiudi()
    del os.environ[canale.AMBIENTE]


# --- voce a due canali ----------------------------------------------------------------------------

def prova_voce() -> None:
    from grillo.parlato import Voce

    detti: queue.Queue = queue.Queue()
    v = Voce(muta=True)
    v.su_detto = lambda n, esito: detti.put((n, esito))
    passo("voce: pronta", v._pronta.wait(30), v.motore)
    hz = 24000
    t = np.arange(hz * 2) / hz  # due secondi di «risposta»
    risposta = (np.sin(2 * np.pi * 220 * t) * 8000).astype(np.int16)
    v.suona_assistente(1, risposta, hz)
    time.sleep(0.3)
    v.di("Invia, pulsante", interrompi=True)  # un focus mentre l'assistente parla: la lettura passa avanti
    v.aspetta(5)
    ancora = v.assistente_parla()
    passo("voce: la lettura passa davanti e la risposta aspetta", ancora and list(v.detto)[-1] == "Invia, pulsante")
    n, esito = detti.get(timeout=6)
    passo("voce: poi la risposta finisce", (n, esito) == (1, "finito"))

    v.suona_assistente(2, risposta, hz)
    time.sleep(0.2)
    v.taci()  # un tasto dell'utente
    n, esito = detti.get(timeout=3)
    passo("voce: un tasto zittisce anche la risposta", (n, esito) == (2, "interrotto") and not v.assistente_parla())

    v.di_assistente("Questa è la risposta detta con la voce del lettore.", 3)
    n, esito = detti.get(timeout=15)
    passo("voce: la voce del lettore dice la risposta", (n, esito) == (3, "finito"))

    v.prepara(["a", "b", "punto"])
    t0 = time.monotonic()
    while sum(1 for k in v._cache if k[1] == v.velocita) < 3 and time.monotonic() - t0 < 12:
        time.sleep(0.1)
    v.di("punto")
    v.aspetta(3)
    pronte = sum(1 for k in v._cache if k[1] == v.velocita)
    passo("voce: frasi brevi pronte in anticipo", v.motore == "piper" and pronte >= 3,
          f"{pronte} pronte, «punto» in {(v.misure[-1][1] if v.misure else 0):.0f} ms" if v.motore == "piper"
          else f"non provato: il motore è «{v.motore}», non piper")
    v.suono("ascolto")
    passo("voce: suono breve", v.suona())


def prova_conferma() -> None:
    """La conferma a voce del nucleo, senza hook: un Lettore finto con i soli pezzi che servono."""
    from grillo.lettore import Lettore
    from grillo.tasti import VK

    class Finto:
        def __init__(self):
            self.detti, self.inviati, self.cattura = [], [], None

        def di(self, testo, **_):
            self.detti.append(testo)

        def invia(self, msg):
            self.inviati.append(msg)

    l = Lettore.__new__(Lettore)
    l.voce = l.tasti = l.canale = Finto()
    l._q = queue.Queue()
    l._conferma = None
    l._chiedi_conferma("Invio la mail a Mario")
    t = l._conferma
    passo("conferma: la domanda si dice subito e i tasti vanno al lettore",
          "Invio la mail a Mario" in l.voce.detti[-1] and l.tasti.cattura is not None)
    l._tasto_conferma(VK["s"], t + 0.1)
    passo("conferma: un tasto premuto prima di sentire la domanda non vale", not l.canale.inviati)
    l._tasto_conferma(VK["x"], t + 1)
    passo("conferma: un altro tasto ridice come rispondere", "Premi S" in l.voce.detti[-1] and not l.canale.inviati)
    l._tasto_conferma(VK["s"], t + 1.2)
    passo("conferma: S conferma e libera la tastiera", l.canale.inviati[-1] == {"t": "confirm", "a": "assistente",
          "v": True, "src": "nucleo"} and l.tasti.cattura is None)
    l._chiedi_conferma("Elimino il file")
    l._tasto_conferma(VK["esc"], l._conferma + 1)
    passo("conferma: Esc annulla", l.canale.inviati[-1]["v"] is False)


def prova_tasti_etichette_backspace() -> None:
    from grillo import comandi, lettore
    from grillo.etichette import Etichette, firma
    from grillo.tasti import VK

    base = comandi.attivi({})
    passo("tasti: senza scelte valgono quelli di base", base == comandi.COMANDI)
    k = (False, False, VK["k"])
    nuovi = comandi.attivi({"leggi_titolo": k, "leggi_ora": None})
    vecchio_t = (False, False, VK["t"])
    passo("tasti: un comando cambia tasto e uno resta senza",
          nuovi.get(k, ("",))[0] == "leggi_titolo" and vecchio_t not in nuovi
          and not any(m == "leggi_ora" for m, _, _ in nuovi.values())
          and nuovi[k][1] == "K", f"{nuovi.get(k)}")
    rubato = comandi.attivi({"leggi_titolo": (False, False, VK["b"])})
    passo("tasti: un tasto preso a un altro comando vince", rubato[(False, False, VK["b"])][0] == "leggi_titolo")
    f = TMP / "tasti.json"
    comandi.salva_personalizzati({"leggi_titolo": k, "leggi_ora": None}, f)
    passo("tasti: si salvano e si rileggono", comandi.personalizzati(f) == {"leggi_titolo": k, "leggi_ora": None})
    passo("tasti: nomi a voce", comandi.nome_tasto((True, True, VK["su"])) == "Control più Maiuscolo più freccia su")

    e = Etichette(TMP / "etichette.json")
    d = {"pid": os.getpid(), "tipo": 50000, "id_auto": "btnAllega", "nome": "", "rect": (10, 10, 16, 16)}
    e.imposta(d, "Allega")
    e2 = Etichette(TMP / "etichette.json")
    passo("etichette: si salvano e si riconoscono dall'AutomationId", e2.nome(d) == "Allega"
          and e2.nome({**d, "id_auto": "altro"}) == "", firma(d) or "")
    vecchie = lettore.ETICHETTE.voci
    lettore.ETICHETTE.voci = e2.voci
    passo("etichette: il lettore dice il nome imparato", lettore.frase(d) == "Allega, pulsante", lettore.frase(d))
    lettore.ETICHETTE.voci = vecchie
    e.imposta(d, "")
    passo("etichette: un nome vuoto toglie l'etichetta", Etichette(TMP / "etichette.json").nome(d) == "")

    c = lettore._cancellato
    passo("backspace: il carattere tolto dalla riga si riconosce",
          c(("ciao mondo", 5), ("ciaomondo", 4)) == " " and c(("abc", 3), ("ab", 2)) == "c")
    passo("backspace: se la riga non torna, si tace",
          c(("ciao", 4), ("cia", 2)) is None and c(None, ("x", 0)) is None and c(("ciao", 0), ("ciao", 0)) is None)


def prova_ricampiona() -> None:
    from grillo.parlato import _ricampiona

    pcm = (np.random.default_rng(0).standard_normal(24000 * 4) * 3000).astype(np.int16)  # 4 s di Kokoro
    t0 = time.perf_counter()
    for _ in range(5):
        _ricampiona(pcm, 24000, 48000)
    ms = (time.perf_counter() - t0) * 1000 / 5
    passo("voce: l'audio di Kokoro si porta a 48 kHz in pochi ms", ms < 50, f"{ms:.1f} ms per 4 s di voce")


def prova_instrada_dizionario() -> None:
    from grillo import instrada
    from grillo.dizionario import Pronuncia

    casi = {"Leggi il titolo.": "leggi_titolo", "Grillo, dove sono?": "dove_sono", "che ore sono": "leggi_ora",
            "Che ore sono a New York?": None, "riassumi la pagina per favore": "riassumi",
            "apri il blocco note": None, "ripeti": "ripeti_risposta"}
    sbagliati = {f: instrada.comando(f) for f, atteso in casi.items() if instrada.comando(f) != atteso}
    passo("comandi detti: la grammatica è stretta", not sbagliati, str(sbagliati) if sbagliati else f"{len(casi)} frasi")
    nome = "comandi detti: il classificatore capisce le parafrasi e lascia il resto al cervello"
    modello = instrada.CARTELLA / "onnx" / instrada.FILE_MODELLO
    if modello.exists():
        t0 = time.perf_counter()
        instrada.prepara(attesa=True)
        caricato = time.perf_counter() - t0
        casi = {"mi leggi il titolo per favore": "leggi_titolo", "parla un po' più veloce": "piu_veloce",
                "che ore sono a Tokyo": None, "rallenta il video": None,
                "fammi un riassunto della riunione di ieri": None, "seleziona tutto il testo": None}
        t0 = time.perf_counter()
        sbagliati = {f: instrada.comando(f) for f, atteso in casi.items() if instrada.comando(f) != atteso}
        ms = (time.perf_counter() - t0) * 1000 / (2 * len(casi))
        passo(nome, not sbagliati,
              str(sbagliati) if sbagliati else f"caricato in {caricato:.1f} s, {ms:.1f} ms a frase")
        instrada._classificatore = None
    else:  # una prova saltata è un errore
        passo(nome, False, f"manca il modello del classificatore: {modello}")
    p = Pronuncia([{"scritto": "ACME", "detto": "a ci emme e", "maiuscole": True},
                   {"scritto": "kokoro", "detto": "Cocòro", "maiuscole": False}])
    detto = p("La sigla ACME, non acme, e la voce Kokoro.")
    passo("dizionario: sostituisce le parole intere", detto == "La sigla a ci emme e, non acme, e la voce Cocòro.", detto)


# --- Grillo intero --------------------------------------------------------------------------------

def prova_intero() -> None:
    from grillo import canale, supervisore

    sup = supervisore.Supervisore(processi=["nucleo", "assistente"])
    os.environ.update(sup.centrale.ambiente())
    arrivati: queue.Queue = queue.Queue()
    io = canale.Collegamento("interfaccia", lambda m, d: arrivati.put(m))
    threading.Thread(target=sup.gira, name="supervisore", daemon=True).start()

    def aspetta(cond, secondi: float, scarta: bool = True):
        fine = time.monotonic() + secondi
        while time.monotonic() < fine:
            try:
                m = arrivati.get(timeout=0.2)
            except queue.Empty:
                continue
            if cond(m):
                return m
        return None

    def collegati() -> set:
        return {f.chi for f in sup.figli.values() if f.collegato}

    t0 = time.monotonic()
    while collegati() != {"nucleo", "assistente"} and time.monotonic() - t0 < 60:
        time.sleep(0.2)
    passo("intero: nucleo e assistente sul canale", collegati() == {"nucleo", "assistente"},
          f"{time.monotonic() - t0:.1f} s")

    r = io.chiedi({"t": "contesto?", "a": "nucleo"}, attesa=5)
    passo("intero: il nucleo dice dove si è", r is not None and "finestra" in r, str(r)[:120] if r else "")

    m = aspetta(lambda m: m.get("t") == "stato" and m.get("s") == "idle", 120)
    passo("intero: l'assistente è pronto", m is not None)
    io.invia({"t": "typed", "a": "assistente", "msg": "Rispondi solo con la parola: pronto."})
    t0 = time.monotonic()
    risposta = aspetta(lambda m: m.get("t") == "testo" and m.get("ruolo") == "grillo", 90)
    passo("intero: l'assistente risponde", risposta is not None,
          f"{(risposta or {}).get('msg', '')[:60]!r} in {time.monotonic() - t0:.1f} s")
    fine = aspetta(lambda m: m.get("t") == "stato" and m.get("s") == "idle", 60)
    passo("intero: la risposta detta dal nucleo finisce", fine is not None)

    io.invia({"t": "typed", "a": "assistente",
              "msg": "Usa lo strumento esegui_powershell per eseguire il comando Get-Date. Non usare altri strumenti."})
    conferma = aspetta(lambda m: m.get("t") == "conferma", 120)
    passo("intero: l'azione rischiosa chiede conferma", conferma is not None, (conferma or {}).get("testo", "")[:80])
    if conferma:
        io.invia({"t": "confirm", "a": "assistente", "v": False, "src": "overlay"})
        annullato = aspetta(lambda m: m.get("t") == "stato" and m.get("msg") == "Annullato", 20)
        passo("intero: «no» dall'interfaccia annulla", annullato is not None)
    aspetta(lambda m: m.get("t") == "stato" and m.get("s") == "idle", 120)

    for chi in ("assistente", "nucleo"):
        f = sup.figli[chi]
        vecchio = f.processo.pid
        t0 = time.monotonic()
        f.processo.kill()
        while (f.processo is None or f.processo.pid == vecchio) and time.monotonic() - t0 < 10:
            time.sleep(0.05)
        riavvio = time.monotonic() - t0
        while chi not in collegati() and time.monotonic() - t0 < 60:
            time.sleep(0.1)
        passo(f"intero: {chi} caduto torna entro 3 s", riavvio < 3 and chi in collegati(),
              f"riavviato in {riavvio:.1f} s, sul canale in {time.monotonic() - t0:.1f} s")
    vivi = [f.processo for f in sup.figli.values() if f.processo]
    t0 = time.monotonic()
    sup.esci.set()
    while any(p.poll() is None for p in vivi) and time.monotonic() - t0 < 8:
        time.sleep(0.1)
    passo("intero: all'uscita si chiudono tutti", all(p.poll() is not None for p in vivi),
          f"{time.monotonic() - t0:.1f} s")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--intero", action="store_true", help="anche Grillo intero, con il modello")
    p.add_argument("--esito", metavar="FILE", help="scrive in FILE l'esito per passo")
    a = p.parse_args()
    try:
        import logging

        logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s: %(message)s")
        prova_canale()
        prova_voce()
        prova_ricampiona()
        prova_conferma()
        prova_tasti_etichette_backspace()
        prova_instrada_dizionario()
        if a.intero:
            prova_intero()
        print(f"\n{sum(e['ok'] for e in esiti)} su {len(esiti)}", flush=True)
    except BaseException as e:
        codice = esito.scrivi(a.esito, "unica", esito.nomi_unici(esiti), esito.motivo(e))
        if isinstance(e, SystemExit) and e.code in (None, 0):  # finita a metà: non è riuscita
            os._exit(codice)
        raise
    os._exit(esito.scrivi(a.esito, "unica", esito.nomi_unici(esiti)))


if __name__ == "__main__":
    main()
