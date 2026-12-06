# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Banco del classificatore dei comandi detti (grillo/route.py) su questo portatile.

    .venv\\Scripts\\python tools\\bench_route.py [--modello int8|fp32|tutti]

La lingua è quella di Grillo (GRILLO_LANGUAGE=it o en): esempi e regole dal suo profilo (grillo/languages),
prove da PROVA (italiano) o PROVA_EN (inglese).

Misura, per la versione int8 e per quella intera di multilingual-e5-small:
- caricamento e memoria;
- tempo di una frase (una alla volta, come arriva da Whisper) con 1, 2 e tutti i thread;
- precisione sulle frasi di PROVA, che non sono negli esempi della lingua (instrada.esempi_di()):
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

from grillo import route  # noqa: E402
from grillo.i18n import current_language  # noqa: E402
from grillo.route import BRAIN, Classifier, Embedding, _clean  # noqa: E402

MODELS = {"int8": "model_qint8_avx512_vnni.onnx", "fp32": "model.onnx"}

# Frasi nuove, scritte come le trascrive Whisper. Per i comandi, altri modi di dirli; per
# l'assistente, soprattutto frasi che somigliano a un comando ma non lo sono.
CHECK: dict[str, list[str]] = {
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
    BRAIN: [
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


# Le stesse prove in inglese: frasi nuove per i comandi, e richieste per l'assistente che somigliano a un comando.
CHECK_EN: dict[str, list[str]] = {
    "leggi_titolo": ["can you read me the title please", "Grillo, which window am I in?", "what window do I have open",
                     "what's the name of this window", "what is the title of this window"],
    "dove_sono": ["tell me where I am now", "um where am I?", "which element am I on", "where did I end up"],
    "leggi_ora": ["can you tell me what time it is?", "what time is it now", "what day is today", "tell me the date",
                  "what's the time right now"],
    "leggi_finestra": ["read me the entire window", "read all the content", "read me the whole window please",
                       "what's written in this window"],
    "leggi_da_qui": ["go ahead and keep reading", "carry on reading", "read from here to the end", "resume reading"],
    "leggi_selezione": ["read the selected part", "what text did I select", "tell me the highlighted text"],
    "leggi_stato": ["what's in the status bar", "read me the status bar", "what does the bar at the bottom say"],
    "leggi_riga": ["reread the line", "read me this line", "what's written on this line"],
    "descrivi_schermata": ["describe the screen for me", "what's on this screen", "tell me what you see on the screen",
                           "what does the screen look like now"],
    "riassumi": ["give me a summary of the page", "summarize this page for me", "what is this screen about",
                 "in a few words what does the page say"],
    "piu_veloce": ["can you speak faster", "speed up your voice", "talk a bit faster"],
    "piu_lento": ["speak more slowly please", "slow down", "talk a bit slower"],
    "piu_forte": ["speak a bit louder", "louder voice please", "raise your voice a bit"],
    "piu_piano": ["lower your voice a bit", "speak more softly", "a bit quieter voice"],
    "ripeti_risposta": ["repeat the answer for me", "sorry I didn't understand can you repeat", "what was that?",
                        "repeat what you said"],
    BRAIN: [
        "what time is it in Tokyo", "what time does the post office close", "what day is my birthday",
        "read Julia's email", "read me Paul's message on Teams", "read the document Luke sent me",
        "summarize Paul's email and reply to him", "give me a summary of yesterday's meeting",
        "summarize the minutes file and send it to everyone", "where are my photos", "where is the contract file",
        "where does Mark live", "open the print window", "close the Word window", "turn up the radio",
        "turn down the computer volume", "put the volume to the max", "describe this photo of Mark",
        "describe the chart in the sales file", "what's in the quote file", "open the document and read all of it to me",
        "read the whole book from the beginning", "write everything in capitals", "redo the last operation",
        "select all the text", "copy the selected line", "type weather London in the search bar",
        "find the row with the total", "change the title of the document", "send the screenshot to Paul",
        "go faster with the download", "slow down the video", "repeat the last message to Mark",
        "repeat the meeting every Monday", "where can I buy a ticket", "what's the weather like in Milan",
        "open the calendar", "write an email to the boss", "create a new folder on the desktop", "turn off the wifi",
        "how long until Christmas", "who won the game yesterday", "set the alarm for seven",
        "open the status bar in Word and turn on word count", "title the document Final Report",
        "read today's news", "make the music louder", "talk to Mark on Teams",
        "log three hours on ticket 4512", "send", "yes", "no", "ok go ahead",
    ],
}


def measure_times(embedder: Embedding, phrases: list[str]) -> list[float]:
    times = []
    for f in phrases:
        t0 = time.perf_counter()
        embedder([_clean(f)])
        times.append((time.perf_counter() - t0) * 1000)
    return times


def outcome(tries: dict[str, list[str]], decisions: dict[str, str | None]) -> dict:
    correct_total = wrong_cases = caught = missed = 0
    errors = []
    for class_name, phrases in tries.items():
        for f in phrases:
            d = decisions[f]
            if class_name == BRAIN:
                if d is not None:
                    caught += 1
                    errors.append(f"assistente preso per {d}: «{f}»")
            elif d == class_name:
                correct_total += 1
            elif d is None:
                missed += 1
            else:
                wrong_cases += 1
                errors.append(f"{class_name} scambiato per {d}: «{f}»")
    return {"giusti": correct_total, "sbagliati": wrong_cases, "presi": caught, "mancati": missed, "errori": errors}


def leave_out(clf: Classifier) -> dict:
    """Validazione incrociata sugli esempi: ognuno deciso dagli altri (somiglianze e vocabolario)."""
    sim = clf.vectors @ clf.vectors.T
    classes = np.array(clf.classes)
    examples = clf.examples
    phrases = [f for listing in examples.values() for f in listing]
    correct_total = errors = 0
    mistakes = []
    for i, (truth, phrase) in enumerate(zip(classes, phrases)):
        scores = {}
        for c in set(classes):
            m = classes == c
            m[i] = False
            if m.any():
                scores[c] = float(sim[i][m].max())
        without = {c: [f for f in listing if f != phrase] for c, listing in examples.items()}
        reduced = Classifier.__new__(Classifier)
        reduced.threshold, reduced.margin = clf.threshold, clf.margin
        reduced.root, reduced.actions = clf.root, clf.actions
        reduced.roots = {c: {w[:clf.root] for f in el for w in route.content(f)} for c, el in without.items()}
        reduced.words = {c: {w for f in el for w in route._words(f)} for c, el in without.items()}
        d = reduced.decide(scores, phrase)
        if (truth == BRAIN and d is not None) or (truth != BRAIN and d not in (None, truth)):
            errors += 1
            mistakes.append(f"{truth} -> {d}: «{phrase}»")
        elif truth != BRAIN and d == truth:
            correct_total += 1
    return {"giusti": correct_total, "errori": errors, "sbagli": mistakes,
            "comandi": sum(1 for c in classes if c != BRAIN)}


def memory(file: str) -> str:
    """Da dove viene la memoria: il tokenizzatore, la sessione, la sessione senza «arena»."""
    import onnxruntime
    from tokenizers import Tokenizer

    proc = psutil.Process()
    out = []
    r0 = proc.memory_info().rss
    tok = Tokenizer.from_file(str(route.FOLDER / "onnx" / "tokenizer.json"))
    r1 = proc.memory_info().rss
    out.append(f"tokenizzatore +{(r1 - r0) / 2**20:.0f} MB")
    for arena in (True, False):
        o = onnxruntime.SessionOptions()
        o.enable_cpu_mem_arena = arena
        a = proc.memory_info().rss
        s = onnxruntime.InferenceSession(str(route.FOLDER / "onnx" / file), sess_options=o,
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
    p.add_argument("--modello", choices=["int8", "fp32", "tutti"], default="tutti", dest='model')
    p.add_argument("--radice", type=int, help="lettere della radice al posto di quelle del profilo (per provarne altre)", dest='root')
    a = p.parse_args()
    trial = CHECK if current_language() == "it" else CHECK_EN
    print(f"Lingua: {current_language()}, radice {a.root or route.profile().stem_length} lettere")
    all_ones = [f for phrases in trial.values() for f in phrases]
    n_commands = sum(len(v) for k, v in trial.items() if k != BRAIN)
    gram = {f: route.grammar(f) for f in all_ones}
    e = outcome(trial, gram)
    print(f"Solo grammatica: {e['giusti']}/{n_commands} comandi riconosciuti, {e['presi']} richieste per l'assistente "
          f"prese per comandi, {e['sbagliati']} scambiati")
    for name in (["int8", "fp32"] if a.model == "tutti" else [a.model]):
        if not (route.FOLDER / "onnx" / MODELS[name]).exists():
            print(f"\n== {name}: manca {MODELS[name]} in {route.FOLDER / 'onnx'}, salto")
            continue
        print(f"\n== {name} ({MODELS[name]}, {(route.FOLDER / 'onnx' / MODELS[name]).stat().st_size / 2**20:.0f} MB)")
        proc = psutil.Process()
        ram0 = proc.memory_info().rss
        t0 = time.perf_counter()
        embedder = Embedding(file=MODELS[name])
        load = time.perf_counter() - t0
        t0 = time.perf_counter()
        clf = Classifier(embedder)
        if a.root:
            clf.root = a.root
            clf.roots = {c: {w[:a.root] for f in el for w in route.content(f)} for c, el in clf.examples.items()}
        examples = time.perf_counter() - t0
        print(f"   caricato in {load:.2f} s, {len(clf.classes)} esempi in {examples:.2f} s, "
              f"memoria +{(proc.memory_info().rss - ram0) / 2**20:.0f} MB")
        for threads in (1, 2, 0):
            e2 = Embedding(file=MODELS[name], threads=threads)
            measure_times(e2, all_ones[:5])  # riscaldamento
            times = measure_times(e2, all_ones)
            print(f"   una frase, {threads or 'tutti i'} thread: mediana {statistics.median(times):.1f} ms, "
                  f"p95 {sorted(times)[int(len(times) * 0.95)]:.1f} ms, massimo {max(times):.1f} ms")
        print(f"   memoria: {memory(MODELS[name])}")
        v = leave_out(clf)
        print(f"   esempi, uno alla volta lasciato fuori: {v['giusti']}/{v['comandi']} comandi riconosciuti, "
              f"{v['errori']} errori")
        for r in v["sbagli"]:
            print("     ~", r)
        vectors = embedder([_clean(f) for f in all_ones])
        scores = {f: clf.scores(f, v) for f, v in zip(all_ones, vectors)}
        dec = {f: (gram[f] or clf.decide(scores[f], f)) for f in all_ones}
        e = outcome(trial, dec)
        print(f"   prove (frasi nuove), soglia {clf.threshold:.2f}, margine {clf.margin:+.2f}: {e['giusti']}/{n_commands} "
              f"comandi riconosciuti, {e['mancati']} al cervello, {e['sbagliati']} scambiati, {e['presi']} richieste "
              f"per l'assistente prese per comandi (su {len(trial[BRAIN])})")
        for r in e["errori"]:
            print("     !", r)
        missed = [f for c, phrases in trial.items() if c != BRAIN for f in phrases if dec[f] is None]
        print("   comandi mandati al cervello:", "; ".join(missed))
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
