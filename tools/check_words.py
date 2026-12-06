# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Fa ascoltare le parole inglesi dell'elenco integrato, prima e dopo la riscrittura.

    .venv\\Scripts\\python tools\\check_words.py              tutte le parole, una alla volta
    .venv\\Scripts\\python tools\\check_words.py --da cloud   riprende da una parola
    .venv\\Scripts\\python tools\\check_words.py --elenco     le stampa soltanto, senza voce

Per ogni parola dice prima com'è scritta e poi la riscrittura, con la voce del lettore scelta nelle
impostazioni e senza dizionario di pronuncia, poi aspetta: Invio se va bene, x se è da rivedere (la
voce la diceva già bene, o la riscrittura è peggio), r per risentirla, q per uscire. Alla fine stampa
le parole da rivedere: si tolgono o si correggono in grillo\\risorse\\pronuncia_inglese.json.
"""

import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from grillo import dictionary  # noqa: E402

PAUSE = 0.4  # secondi tra la parola com'è scritta e la riscrittura


def arguments(argv: list[str]) -> tuple[str, bool]:
    """(parola da cui riprendere, in minuscolo; solo elenco)."""
    since, listing, rest = "", False, list(argv)
    while rest:
        a = rest.pop(0)
        if a == "--elenco":
            listing = True
        elif a == "--da" and rest:
            since = rest.pop(0).strip().lower()
        else:
            raise SystemExit(__doc__)
    return since, listing


def index_from(voices: list[dict], since: str) -> int:
    """La posizione da cui riprendere: la parola, o la prima che viene dopo in ordine alfabetico."""
    return next((i for i, v in enumerate(voices) if v["written"] >= since), len(voices))


def listen(voices: list[dict]) -> list[dict]:
    """Dice ogni voce e chiede com'è andata. Torna quelle da rivedere."""
    from grillo import events  # noqa: F401  COM multithread, come nel lettore
    from grillo.speech import Speaker

    voice = Speaker()  # senza dizionario: la parola scritta deve sentirsi com'è
    to_review = []
    for n, v in enumerate(voices, 1):
        print(f"{n}/{len(voices)}  {v['written']} -> {v['spoken']}")
        while True:
            voice.say(v["written"], force=True)
            voice.wait_for()
            time.sleep(PAUSE)
            voice.say(v["spoken"], force=True)
            voice.wait_for()
            answer = input("  Invio va bene, x da rivedere, r risenti, q esci: ").strip().lower()
            if answer != "r":
                break
        if answer == "q":
            break
        if answer == "x":
            to_review.append(v)
    return to_review


def main(argv: list[str] | None = None) -> int:
    since, listing = arguments(sys.argv[1:] if argv is None else argv)
    voices = sorted(dictionary.read_built_in(), key=lambda v: v["written"])
    voices = voices[index_from(voices, since):]
    if listing:
        for v in voices:
            print(f"{v['written']} -> {v['spoken']}")
        return 0
    to_review = listen(voices)
    print(f"\nDa rivedere: {len(to_review)}")
    for v in to_review:
        print(f"{v['written']} -> {v['spoken']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
