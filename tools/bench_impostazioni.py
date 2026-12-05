# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prova dal vivo delle impostazioni con il lettore di Grillo (criterio della fase 5 del piano).

    .venv\\Scripts\\python tools\\bench_impostazioni.py

Apre la finestra delle impostazioni (python -m grillo --impostazioni, in un altro processo, con
un file delle impostazioni di prova) e la percorre con tasti veri: per ogni categoria freccia giù,
Tab nella pagina e Maiuscolo+Tab per tornare all'elenco. Controlla che il lettore dica il nome
della categoria e quello del primo controllo della pagina, e dopo quanto. Alla fine Esc: niente
viene salvato. Per un minuto circa tastiera e primo piano sono occupati: non toccare niente.
"""

import faulthandler
import logging
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
TMP = Path(tempfile.mkdtemp(prefix="grillo-bench-impostazioni-"))
os.environ["GRILLO_IMPOSTAZIONI"] = str(TMP / "impostazioni.json")
os.environ["GRILLO_CRITERI"] = "nessuno"

from bench_lettore import in_primo_piano, tasto, user32  # noqa: E402

from grillo import impostazioni as I  # noqa: E402
from grillo.i18n import _  # noqa: E402
from grillo.lettore import Lettore  # noqa: E402
from grillo.parlato import Voce  # noqa: E402

TITOLO = _("Grillo settings")  # il titolo della finestra, nella lingua di Grillo
TAB, MAIUSC, GIU, INS, ESC = 0x09, 0x10, 0x28, 0x2D, 0x1B
PAUSA = 0.7


def attesi() -> list[tuple[str, str]]:
    """(categoria, primo controllo della pagina) nell'ordine della finestra."""
    out = []
    for cat in I.CATEGORIE:
        nome = I.nome_categoria(cat)
        if cat == "avanzate":
            out.append((nome, _("Export the settings")))
            continue
        tutte = [imp for imp in I.SCHEMA.values() if imp.categoria == cat]
        voci = [imp for imp in tutte if not imp.avanzata] or tutte  # solo avanzate: la pagina le mostra
        if voci:
            out.append((nome, voci[0].testo_etichetta()))
    return out


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    faulthandler.dump_traceback_later(150, exit=True)
    figlio = subprocess.Popen([sys.executable, "-m", "grillo", "--impostazioni"], cwd=ROOT)
    passi = []
    try:
        lettore = Lettore(voce=Voce(muta=True), anche_finti=True, con_ricevitori=False)
        if not lettore.pronto():
            sys.exit("Il lettore non è partito")
        hwnd, fine = 0, time.monotonic() + 30
        while not hwnd and time.monotonic() < fine:
            hwnd = user32.FindWindowW(None, TITOLO)
            time.sleep(0.1)
        if not hwnd or not in_primo_piano(hwnd):
            sys.exit("La finestra delle impostazioni non si è aperta in primo piano (PC bloccato?)")
        voce = lettore.voce

        def passo(nome: str, azione, atteso: str) -> None:
            voce.aspetta(4)
            if user32.GetForegroundWindow() != hwnd:
                raise RuntimeError("la finestra ha perso il primo piano: prova interrotta")
            n_detto, n_misure = len(voce.detto), len(voce.misure)
            azione()
            time.sleep(PAUSA)
            detto = list(voce.detto)[n_detto:]
            ms = [m for _, m in list(voce.misure)[n_misure:]]
            passi.append({"passo": nome, "atteso": atteso, "detto": detto, "ms": ms[0] if ms else None,
                          "ok": any(atteso.lower() in d.lower() for d in detto)})

        time.sleep(1.0)
        for i, (categoria, primo) in enumerate(attesi()):
            if i == 0:  # l'elenco è già sulla prima categoria: Grillo+Tab la dice
                passo(f"Grillo+Tab: {categoria}", lambda: (tasto(INS, su=False), tasto(TAB), tasto(INS, giu=False)),
                      categoria)
            else:
                passo(f"Giù: {categoria}", lambda: tasto(GIU), categoria)
            passo(f"Tab: {primo}", lambda: tasto(TAB), primo)
            passo("Maiuscolo+Tab: elenco", lambda: (tasto(MAIUSC, su=False), tasto(TAB), tasto(MAIUSC, giu=False)),
                  categoria)
        voce.aspetta(4)
        tasto(ESC)
        time.sleep(1.5)
        passi.append({"passo": "Esc: chiude la finestra", "atteso": "chiusa", "detto": [], "ms": None,
                      "ok": not user32.IsWindow(hwnd)})
        lettore.tasti.chiudi()
    finally:
        try:
            figlio.wait(5)
        except subprocess.TimeoutExpired:
            figlio.kill()
    tempi = [p["ms"] for p in passi if p["ms"] is not None]
    for p in passi:
        ms = f"{p['ms']:.0f} ms" if p["ms"] is not None else "  -  "
        print(f"  {'ok ' if p['ok'] else 'NO '} {p['passo'][:44]:44s} {ms:>7s}"
              + ("" if p["ok"] else f"  atteso «{p['atteso']}», detto {p['detto']}"))
    giusti = sum(p["ok"] for p in passi)
    salvato = (TMP / "impostazioni.json").exists()
    print(f"\n{giusti}/{len(passi)} passi giusti; file delle impostazioni {'SCRITTO' if salvato else 'non toccato'}. "
          f"Dal tasto al primo suono (muto): mediana {statistics.median(tempi):.0f} ms, "
          f"p95 {sorted(tempi)[max(0, round(len(tempi) * 0.95) - 1)]:.0f} ms, massimo {max(tempi):.0f} ms")


if __name__ == "__main__":
    main()
