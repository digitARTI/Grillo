# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Bench of the spoken-command classifier (grillo/route.py) on this laptop.

    .venv\\Scripts\\python tools\\bench_route.py [--model int8|fp32|all]

The language is Grillo's (GRILLO_LANGUAGE=it or en): examples and rules from its profile (grillo/languages),
tests from CHECK (Italian) or CHECK_EN (English).

Measures, for the int8 version and for the full one of multilingual-e5-small:
- loading and memory;
- time of one sentence (one at a time, as it arrives from Whisper) with 1, 2 and all the threads;
- accuracy on the CHECK sentences, which are not in the language's examples (route.examples_of()):
  commands recognized, wrong commands, requests for the assistant taken for commands.

The thresholds are chosen on the examples (leaving one out at a time), not on the tests: the tests
say how it does on new sentences. The rule: no request for the assistant taken for a command,
no command mistaken for another; then as many commands recognized as possible.
"""

import argparse

from cliflags import add_flag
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

# New sentences, written as Whisper transcribes them. For commands, other ways of saying them; for
# the assistant, mostly sentences that look like a command but are not.
CHECK: dict[str, list[str]] = {
    "read_title": ["mi leggi il titolo per favore", "Grillo, in che finestra mi trovo?", "che finestra ho aperto",
                     "come si chiama la finestra", "qual è il titolo di questa finestra"],
    "where_am_i": ["dimmi dove mi trovo adesso", "ehm dove sono?", "su quale elemento mi trovo", "dove sono finito"],
    "read_time": ["sai dirmi che ore sono?", "che ore sono adesso", "oggi che giorno è", "mi dici la data",
                  "che ora abbiamo"],
    "read_window": ["leggimi l'intera finestra", "leggi tutto il contenuto", "leggimi tutta la finestra per favore",
                       "cosa c'è scritto in questa finestra"],
    "read_from_here": ["continua pure a leggere", "vai avanti con la lettura", "leggi da qui fino alla fine",
                     "riprendi a leggere"],
    "read_selection": ["leggi la parte selezionata", "che testo ho selezionato", "dimmi il testo evidenziato"],
    "read_status_bar": ["cosa c'è nella barra di stato", "leggimi la barra di stato", "cosa dice la barra in basso"],
    "read_line": ["rileggi la riga", "leggimi questa riga", "che c'è scritto su questa riga"],
    "describe_screen": ["descrivimi lo schermo", "cosa c'è in questa schermata", "dimmi cosa vedi sullo schermo",
                           "com'è fatto lo schermo adesso"],
    "summarize": ["fammi un riassunto della pagina", "riassumimi questa pagina", "di che parla questa schermata",
                 "in poche parole cosa dice la pagina"],
    "faster": ["puoi parlare più veloce", "velocizza la voce", "parla un po' più veloce"],
    "slower": ["parla più lentamente per favore", "rallenta", "parla un po' più lento"],
    "louder": ["parla un po' più forte", "voce più alta per favore", "alza un po' la voce"],
    "quieter": ["abbassa un po' la voce", "parla più piano di volume", "voce un po' più bassa"],
    "repeat_answer": ["ripetimi la risposta", "scusa non ho capito puoi ripetere", "come hai detto?",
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


# The same tests in English: new sentences for the commands, and requests for the assistant that look like a command.
CHECK_EN: dict[str, list[str]] = {
    "read_title": ["can you read me the title please", "Grillo, which window am I in?", "what window do I have open",
                     "what's the name of this window", "what is the title of this window"],
    "where_am_i": ["tell me where I am now", "um where am I?", "which element am I on", "where did I end up"],
    "read_time": ["can you tell me what time it is?", "what time is it now", "what day is today", "tell me the date",
                  "what's the time right now"],
    "read_window": ["read me the entire window", "read all the content", "read me the whole window please",
                       "what's written in this window"],
    "read_from_here": ["go ahead and keep reading", "carry on reading", "read from here to the end", "resume reading"],
    "read_selection": ["read the selected part", "what text did I select", "tell me the highlighted text"],
    "read_status_bar": ["what's in the status bar", "read me the status bar", "what does the bar at the bottom say"],
    "read_line": ["reread the line", "read me this line", "what's written on this line"],
    "describe_screen": ["describe the screen for me", "what's on this screen", "tell me what you see on the screen",
                           "what does the screen look like now"],
    "summarize": ["give me a summary of the page", "summarize this page for me", "what is this screen about",
                 "in a few words what does the page say"],
    "faster": ["can you speak faster", "speed up your voice", "talk a bit faster"],
    "slower": ["speak more slowly please", "slow down", "talk a bit slower"],
    "louder": ["speak a bit louder", "louder voice please", "raise your voice a bit"],
    "quieter": ["lower your voice a bit", "speak more softly", "a bit quieter voice"],
    "repeat_answer": ["repeat the answer for me", "sorry I didn't understand can you repeat", "what was that?",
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
    """Where the memory comes from: the tokenizer, the session, the session without the «arena»."""
    import onnxruntime
    from tokenizers import Tokenizer

    proc = psutil.Process()
    out = []
    r0 = proc.memory_info().rss
    tok = Tokenizer.from_file(str(route.folder() / "onnx" / "tokenizer.json"))
    r1 = proc.memory_info().rss
    out.append(f"tokenizer +{(r1 - r0) / 2**20:.0f} MB")
    for arena in (True, False):
        o = onnxruntime.SessionOptions()
        o.enable_cpu_mem_arena = arena
        a = proc.memory_info().rss
        s = onnxruntime.InferenceSession(str(route.folder() / "onnx" / file), sess_options=o,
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
    add_flag(p, "--model", "--modello", choices=["int8", "fp32", "all", "tutti"], default="all", dest='model')
    add_flag(p, "--root", "--radice", type=int, help="stem letters in place of the profile's (to try others)", dest='root')
    a = p.parse_args()
    trial = CHECK if current_language() == "it" else CHECK_EN
    print(f"Language: {current_language()}, stem {a.root or route.profile().stem_length} letters")
    all_ones = [f for phrases in trial.values() for f in phrases]
    n_commands = sum(len(v) for k, v in trial.items() if k != BRAIN)
    gram = {f: route.grammar(f) for f in all_ones}
    e = outcome(trial, gram)
    print(f"Grammar only: {e['giusti']}/{n_commands} commands recognized, {e['presi']} requests for the assistant "
          f"taken for commands, {e['sbagliati']} mixed up")
    for name in (["int8", "fp32"] if a.model in ("all", "tutti") else [a.model]):
        if not (route.folder() / "onnx" / MODELS[name]).exists():
            print(f"\n== {name}: {MODELS[name]} missing in {route.folder() / 'onnx'}, skipping")
            continue
        print(f"\n== {name} ({MODELS[name]}, {(route.folder() / 'onnx' / MODELS[name]).stat().st_size / 2**20:.0f} MB)")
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
        print(f"   loaded in {load:.2f} s, {len(clf.classes)} examples in {examples:.2f} s, "
              f"memory +{(proc.memory_info().rss - ram0) / 2**20:.0f} MB")
        for threads in (1, 2, 0):
            e2 = Embedding(file=MODELS[name], threads=threads)
            measure_times(e2, all_ones[:5])  # warm-up
            times = measure_times(e2, all_ones)
            print(f"   one sentence, {threads or 'all'} threads: median {statistics.median(times):.1f} ms, "
                  f"p95 {sorted(times)[int(len(times) * 0.95)]:.1f} ms, maximum {max(times):.1f} ms")
        print(f"   memory: {memory(MODELS[name])}")
        v = leave_out(clf)
        print(f"   examples, one at a time left out: {v['giusti']}/{v['comandi']} commands recognized, "
              f"{v['errori']} errors")
        for r in v["sbagli"]:
            print("     ~", r)
        vectors = embedder([_clean(f) for f in all_ones])
        scores = {f: clf.scores(f, v) for f, v in zip(all_ones, vectors)}
        dec = {f: (gram[f] or clf.decide(scores[f], f)) for f in all_ones}
        e = outcome(trial, dec)
        print(f"   tests (new sentences), threshold {clf.threshold:.2f}, margin {clf.margin:+.2f}: {e['giusti']}/{n_commands} "
              f"commands recognized, {e['mancati']} to the brain, {e['sbagliati']} mixed up, {e['presi']} requests "
              f"for the assistant taken for commands (of {len(trial[BRAIN])})")
        for r in e["errori"]:
            print("     !", r)
        missed = [f for c, phrases in trial.items() if c != BRAIN for f in phrases if dec[f] is None]
        print("   commands sent to the brain:", "; ".join(missed))
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
