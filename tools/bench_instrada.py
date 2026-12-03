# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Banco del classificatore dei comandi detti (grillo/instrada.py) su questo portatile.

    .venv\\Scripts\\python tools\\bench_instrada.py [--modello int8|fp32|tutti]

Misura, per la versione int8 e per quella intera di multilingual-e5-small:
- caricamento e memoria;
- tempo di una frase (una alla volta, come arriva da Whisper) con 1, 2 e tutti i thread;
- precisione sulle frasi di PROVA, che non sono negli esempi di instrada.ESEMPI:
  comandi riconosciuti, comandi sbagliati, richieste per l'assistente prese per comandi.

Le soglie si scelgono sugli esempi (lasciandone fuori uno alla volta), non sulle prove: le prove
dicono come va su frasi nuove. La regola: nessuna richiesta per l'assistente presa per un comando,
nessun comando scambiato con un altro; poi più comandi riconosciuti possibile.
"""

import argparse
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import psutil  # noqa: E402

from grillo import instrada  # noqa: E402
from grillo.instrada import CERVELLO, ESEMPI, Classificatore, Embedding, _pulisci  # noqa: E402

MODELLI = {"int8": "model_qint8_avx512_vnni.onnx", "fp32": "model.onnx"}

# Frasi nuove, scritte come le trascrive Whisper. Per i comandi, altri modi di dirli; per
# l'assistente, soprattutto frasi che somigliano a un comando ma non lo sono.
PROVA: dict[str, list[str]] = {
    "leggi_titolo": ["mi leggi il titolo per favore", "Grillo, in che finestra mi trovo?", "che finestra ho aperto",
                     "come si chiama la finestra", "qual è il titolo di questa finestra"],
    "dove_sono": ["dimmi dove mi trovo adesso", "ehm dove sono?", "su quale elemento mi trovo", "dove sono finito"],
    "leggi_ora": ["sai dirmi che ore sono?", "che ore sono adesso", "oggi che giorno è", "mi dici la data",
                  "che ora abbiamo"],
    "leggi_finestra": ["leggimi l'intera finestra", "leggi tutto il contenuto", "leggimi tutta la finestra per favore",
                       "cosa c'è scritto in questa finestra"],
    "leggi_da_qui": ["continua pure a leggere", "vai avanti con la lettura", "leggi da qui fino alla fine",
                     "riprendi a leggere"],
    "leggi_selezione": ["leggi la parte selezionata", "che testo ho selezionato", "dimmi il testo evidenziato"],
    "leggi_stato": ["cosa c'è nella barra di stato", "leggimi la barra di stato", "cosa dice la barra in basso"],
    "leggi_riga": ["rileggi la riga", "leggimi questa riga", "che c'è scritto su questa riga"],
    "descrivi_schermata": ["descrivimi lo schermo", "cosa c'è in questa schermata", "dimmi cosa vedi sullo schermo",
                           "com'è fatto lo schermo adesso"],
    "riassumi": ["fammi un riassunto della pagina", "riassumimi questa pagina", "di che parla questa schermata",
                 "in poche parole cosa dice la pagina"],
    "piu_veloce": ["puoi parlare più veloce", "velocizza la voce", "parla un po' più veloce"],
    "piu_lento": ["parla più lentamente per favore", "rallenta", "parla un po' più lento"],
    "piu_forte": ["parla un po' più forte", "voce più alta per favore", "alza un po' la voce"],
    "piu_piano": ["abbassa un po' la voce", "parla più piano di volume", "voce un po' più bassa"],
    "ripeti_risposta": ["ripetimi la risposta", "scusa non ho capito puoi ripetere", "come hai detto?",
                        "mi ripeti quello che hai detto"],
    CERVELLO: [
        "che ore sono a Tokyo", "a che ora chiude la posta", "che giorno è il mio compleanno",
        "leggi la mail di Giulia", "leggimi il messaggio di Paolo su Teams", "leggi il documento che mi ha mandato Luca",
        "riassumi la mail di Paolo e rispondigli", "fammi un riassunto della riunione di ieri",
        "riassumi il file verbale e mandalo a tutti", "dove sono le mie foto", "dove si trova il file del contratto",
        "dove abita Mario", "apri la finestra di stampa", "chiudi la finestra di Word", "alza il volume della radio",
        "abbassa il volume del computer", "metti il volume al massimo", "descrivi questa foto di Mario",
        "descrivi il grafico nel file vendite", "cosa c'è nel file preventivo", "apri il documento e leggimelo tutto",
        "leggi tutto il libro dall'inizio", "scrivi tutto in maiuscolo", "rifai l'ultima operazione",
        "seleziona tutto il testo", "copia la riga selezionata", "scrivi nella barra di ricerca meteo Roma",
        "cerca la riga con il totale", "cambia il titolo del documento", "manda la schermata a Paolo",
        "vai più veloce con il download", "rallenta il video", "ripeti l'ultimo messaggio a Mario",
        "ripeti la riunione ogni lunedì", "dove posso comprare un biglietto", "che tempo fa a Milano",
        "apri il calendario", "scrivi una mail al capo", "crea una cartella nuova sul desktop", "spegni il wifi",
        "quanto manca a Natale", "chi ha vinto la partita ieri", "imposta la sveglia alle sette",
        "apri la barra di stato di Word e attiva il conteggio parole", "titola il documento Relazione finale",
        "leggi le notizie di oggi", "metti la musica più forte", "parla con Mario su Teams",
        "registra tre ore sul ticket 4512", "invia", "sì", "no", "ok procedi",
    ],
}


def misura_tempi(emb: Embedding, frasi: list[str]) -> list[float]:
    tempi = []
    for f in frasi:
        t0 = time.perf_counter()
        emb([_pulisci(f)])
        tempi.append((time.perf_counter() - t0) * 1000)
    return tempi


def esito(prove: dict[str, list[str]], decisioni: dict[str, str | None]) -> dict:
    giusti = sbagliati = presi = mancati = 0
    errori = []
    for classe, frasi in prove.items():
        for f in frasi:
            d = decisioni[f]
            if classe == CERVELLO:
                if d is not None:
                    presi += 1
                    errori.append(f"assistente preso per {d}: «{f}»")
            elif d == classe:
                giusti += 1
            elif d is None:
                mancati += 1
            else:
                sbagliati += 1
                errori.append(f"{classe} scambiato per {d}: «{f}»")
    return {"giusti": giusti, "sbagliati": sbagliati, "presi": presi, "mancati": mancati, "errori": errori}


def lascia_fuori(clf: Classificatore) -> dict:
    """Validazione incrociata sugli esempi: ognuno deciso dagli altri (somiglianze e vocabolario)."""
    sim = clf.vettori @ clf.vettori.T
    classi = np.array(clf.classi)
    frasi = [f for elenco in ESEMPI.values() for f in elenco]
    giusti = errori = 0
    sbagli = []
    for i, (vera, frase) in enumerate(zip(classi, frasi)):
        punteggi = {}
        for c in set(classi):
            m = classi == c
            m[i] = False
            if m.any():
                punteggi[c] = float(sim[i][m].max())
        senza = {c: [f for f in elenco if f != frase] for c, elenco in ESEMPI.items()}
        ridotto = Classificatore.__new__(Classificatore)
        ridotto.soglia, ridotto.margine = clf.soglia, clf.margine
        ridotto.radici = {c: {w[:instrada.RADICE] for f in el for w in instrada.contenuto(f)} for c, el in senza.items()}
        ridotto.parole = {c: {w for f in el for w in instrada._parole(f)} for c, el in senza.items()}
        d = ridotto.decidi(punteggi, frase)
        if (vera == CERVELLO and d is not None) or (vera != CERVELLO and d not in (None, vera)):
            errori += 1
            sbagli.append(f"{vera} -> {d}: «{frase}»")
        elif vera != CERVELLO and d == vera:
            giusti += 1
    return {"giusti": giusti, "errori": errori, "sbagli": sbagli,
            "comandi": sum(1 for c in classi if c != CERVELLO)}


def memoria(file: str) -> str:
    """Da dove viene la memoria: il tokenizzatore, la sessione, la sessione senza «arena»."""
    import onnxruntime
    from tokenizers import Tokenizer

    proc = psutil.Process()
    out = []
    r0 = proc.memory_info().rss
    tok = Tokenizer.from_file(str(instrada.CARTELLA / "onnx" / "tokenizer.json"))
    r1 = proc.memory_info().rss
    out.append(f"tokenizzatore +{(r1 - r0) / 2**20:.0f} MB")
    for arena in (True, False):
        o = onnxruntime.SessionOptions()
        o.enable_cpu_mem_arena = arena
        a = proc.memory_info().rss
        s = onnxruntime.InferenceSession(str(instrada.CARTELLA / "onnx" / file), sess_options=o,
                                         providers=["CPUExecutionProvider"])
        b = proc.memory_info().rss
        ids = np.array([tok.encode("query: leggi il titolo della finestra").ids], np.int64)
        feed = {"input_ids": ids, "attention_mask": np.ones_like(ids)}
        if "token_type_ids" in {i.name for i in s.get_inputs()}:
            feed["token_type_ids"] = np.zeros_like(ids)
        s.run(None, feed)
        c = proc.memory_info().rss
        out.append(f"sessione{'' if arena else ' senza arena'} +{(b - a) / 2**20:.0f} MB, dopo una frase "
                   f"+{(c - a) / 2**20:.0f} MB")
        del s
    return "; ".join(out)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--modello", choices=["int8", "fp32", "tutti"], default="tutti")
    a = p.parse_args()
    tutte = [f for frasi in PROVA.values() for f in frasi]
    n_comandi = sum(len(v) for k, v in PROVA.items() if k != CERVELLO)
    gram = {f: instrada.grammatica(f) for f in tutte}
    e = esito(PROVA, gram)
    print(f"Solo grammatica: {e['giusti']}/{n_comandi} comandi riconosciuti, {e['presi']} richieste per l'assistente "
          f"prese per comandi, {e['sbagliati']} scambiati")
    for nome in (["int8", "fp32"] if a.modello == "tutti" else [a.modello]):
        if not (instrada.CARTELLA / "onnx" / MODELLI[nome]).exists():
            print(f"\n== {nome}: manca {MODELLI[nome]} in {instrada.CARTELLA / 'onnx'}, salto")
            continue
        print(f"\n== {nome} ({MODELLI[nome]}, {(instrada.CARTELLA / 'onnx' / MODELLI[nome]).stat().st_size / 2**20:.0f} MB)")
        proc = psutil.Process()
        ram0 = proc.memory_info().rss
        t0 = time.perf_counter()
        emb = Embedding(file=MODELLI[nome])
        carica = time.perf_counter() - t0
        t0 = time.perf_counter()
        clf = Classificatore(emb)
        esempi = time.perf_counter() - t0
        print(f"   caricato in {carica:.2f} s, {len(clf.classi)} esempi in {esempi:.2f} s, "
              f"memoria +{(proc.memory_info().rss - ram0) / 2**20:.0f} MB")
        for fili in (1, 2, 0):
            e2 = Embedding(file=MODELLI[nome], fili=fili)
            misura_tempi(e2, tutte[:5])  # riscaldamento
            tempi = misura_tempi(e2, tutte)
            print(f"   una frase, {fili or 'tutti i'} thread: mediana {statistics.median(tempi):.1f} ms, "
                  f"p95 {sorted(tempi)[int(len(tempi) * 0.95)]:.1f} ms, massimo {max(tempi):.1f} ms")
        print(f"   memoria: {memoria(MODELLI[nome])}")
        v = lascia_fuori(clf)
        print(f"   esempi, uno alla volta lasciato fuori: {v['giusti']}/{v['comandi']} comandi riconosciuti, "
              f"{v['errori']} errori")
        for r in v["sbagli"]:
            print("     ~", r)
        vettori = emb([_pulisci(f) for f in tutte])
        punteggi = {f: clf.punteggi(f, v) for f, v in zip(tutte, vettori)}
        dec = {f: (gram[f] or clf.decidi(punteggi[f], f)) for f in tutte}
        e = esito(PROVA, dec)
        print(f"   prove (frasi nuove), soglia {clf.soglia:.2f}, margine {clf.margine:+.2f}: {e['giusti']}/{n_comandi} "
              f"comandi riconosciuti, {e['mancati']} al cervello, {e['sbagliati']} scambiati, {e['presi']} richieste "
              f"per l'assistente prese per comandi (su {len(PROVA[CERVELLO])})")
        for r in e["errori"]:
            print("     !", r)
        mancati = [f for c, frasi in PROVA.items() if c != CERVELLO for f in frasi if dec[f] is None]
        print("   comandi mandati al cervello:", "; ".join(mancati))
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
