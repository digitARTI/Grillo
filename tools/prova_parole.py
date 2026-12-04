# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Fa ascoltare le parole inglesi dell'elenco integrato, prima e dopo la riscrittura.

    .venv\\Scripts\\python tools\\prova_parole.py              tutte le parole, una alla volta
    .venv\\Scripts\\python tools\\prova_parole.py --da cloud   riprende da una parola
    .venv\\Scripts\\python tools\\prova_parole.py --elenco     le stampa soltanto, senza voce

Per ogni parola dice prima com'è scritta e poi la riscrittura, con la voce del lettore scelta nelle
impostazioni e senza dizionario di pronuncia, poi aspetta: Invio se va bene, x se è da rivedere (la
voce la diceva già bene, o la riscrittura è peggio), r per risentirla, q per uscire. Alla fine stampa
le parole da rivedere: si tolgono o si correggono in grillo\\risorse\\pronuncia_inglese.json.
"""

import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from grillo import dizionario  # noqa: E402

PAUSA = 0.4  # secondi tra la parola com'è scritta e la riscrittura


def argomenti(argv: list[str]) -> tuple[str, bool]:
    """(parola da cui riprendere, in minuscolo; solo elenco)."""
    da, elenco, resto = "", False, list(argv)
    while resto:
        a = resto.pop(0)
        if a == "--elenco":
            elenco = True
        elif a == "--da" and resto:
            da = resto.pop(0).strip().lower()
        else:
            raise SystemExit(__doc__)
    return da, elenco


def da_dove(voci: list[dict], da: str) -> int:
    """La posizione da cui riprendere: la parola, o la prima che viene dopo in ordine alfabetico."""
    return next((i for i, v in enumerate(voci) if v["scritto"] >= da), len(voci))


def ascolta(voci: list[dict]) -> list[dict]:
    """Dice ogni voce e chiede com'è andata. Torna quelle da rivedere."""
    from grillo import eventi  # noqa: F401  COM multithread, come nel lettore
    from grillo.parlato import Voce

    voce = Voce()  # senza dizionario: la parola scritta deve sentirsi com'è
    da_rivedere = []
    for n, v in enumerate(voci, 1):
        print(f"{n}/{len(voci)}  {v['scritto']} -> {v['detto']}")
        while True:
            voce.di(v["scritto"], forza=True)
            voce.aspetta()
            time.sleep(PAUSA)
            voce.di(v["detto"], forza=True)
            voce.aspetta()
            risposta = input("  Invio va bene, x da rivedere, r risenti, q esci: ").strip().lower()
            if risposta != "r":
                break
        if risposta == "q":
            break
        if risposta == "x":
            da_rivedere.append(v)
    return da_rivedere


def main(argv: list[str] | None = None) -> int:
    da, elenco = argomenti(sys.argv[1:] if argv is None else argv)
    voci = sorted(dizionario.leggi_integrate(), key=lambda v: v["scritto"])
    voci = voci[da_dove(voci, da):]
    if elenco:
        for v in voci:
            print(f"{v['scritto']} -> {v['detto']}")
        return 0
    da_rivedere = ascolta(voci)
    print(f"\nDa rivedere: {len(da_rivedere)}")
    for v in da_rivedere:
        print(f"{v['scritto']} -> {v['detto']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
