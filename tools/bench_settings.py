# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prova dal vivo delle impostazioni con il lettore di Grillo (criterio della fase 5 del piano).

    .venv\\Scripts\\python tools\\bench_settings.py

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

from bench_reader import in_foreground, key, user32  # noqa: E402

from grillo import settings as I  # noqa: E402
from grillo.i18n import _  # noqa: E402
from grillo.reader import Reader  # noqa: E402
from grillo.speech import Speaker  # noqa: E402

TITLE = _("Grillo settings")  # il titolo della finestra, nella lingua di Grillo
TAB, SHIFT, DOWN, INS, ESC = 0x09, 0x10, 0x28, 0x2D, 0x1B
PAUSE = 0.7


def expected() -> list[tuple[str, str]]:
    """(categoria, primo controllo della pagina) nell'ordine della finestra."""
    out = []
    for cat in I.CATEGORIES:
        name = I.category_name(cat)
        if cat == "avanzate":
            out.append((name, _("Export the settings")))
            continue
        all_ones = [spec for spec in I.SCHEMA.values() if spec.category == cat]
        voices = [spec for spec in all_ones if not spec.advanced] or all_ones  # solo avanzate: la pagina le mostra
        if voices:
            out.append((name, voices[0].label_text()))
    return out


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    faulthandler.dump_traceback_later(150, exit=True)
    child = subprocess.Popen([sys.executable, "-m", "grillo", "--impostazioni"], cwd=ROOT)
    steps = []
    try:
        reader = Reader(voice=Speaker(mute=True), also_injected=True, with_receivers=False)
        if not reader.ready_flag():
            sys.exit("Il lettore non è partito")
        hwnd, end = 0, time.monotonic() + 30
        while not hwnd and time.monotonic() < end:
            hwnd = user32.FindWindowW(None, TITLE)
            time.sleep(0.1)
        if not hwnd or not in_foreground(hwnd):
            sys.exit("La finestra delle impostazioni non si è aperta in primo piano (PC bloccato?)")
        voice = reader.voice

        def step(name: str, action, expected: str) -> None:
            voice.wait_for(4)
            if user32.GetForegroundWindow() != hwnd:
                raise RuntimeError("la finestra ha perso il primo piano: prova interrotta")
            n_spoken, n_measures = len(voice.spoken), len(voice.measures)
            action()
            time.sleep(PAUSE)
            spoken = list(voice.spoken)[n_spoken:]
            ms = [m for _, m in list(voice.measures)[n_measures:]]
            steps.append({"passo": name, "atteso": expected, "detto": spoken, "ms": ms[0] if ms else None,
                          "ok": any(expected.lower() in d.lower() for d in spoken)})

        time.sleep(1.0)
        for i, (category, first) in enumerate(expected()):
            if i == 0:  # l'elenco è già sulla prima categoria: Grillo+Tab la dice
                step(f"Grillo+Tab: {category}", lambda: (key(INS, up=False), key(TAB), key(INS, down=False)),
                      category)
            else:
                step(f"Giù: {category}", lambda: key(DOWN), category)
            step(f"Tab: {first}", lambda: key(TAB), first)
            step("Maiuscolo+Tab: elenco", lambda: (key(SHIFT, up=False), key(TAB), key(SHIFT, down=False)),
                  category)
        voice.wait_for(4)
        key(ESC)
        time.sleep(1.5)
        steps.append({"passo": "Esc: chiude la finestra", "atteso": "chiusa", "detto": [], "ms": None,
                      "ok": not user32.IsWindow(hwnd)})
        reader.keys.close()
    finally:
        try:
            child.wait(5)
        except subprocess.TimeoutExpired:
            child.kill()
    times = [p["ms"] for p in steps if p["ms"] is not None]
    for p in steps:
        ms = f"{p['ms']:.0f} ms" if p["ms"] is not None else "  -  "
        print(f"  {'ok ' if p['ok'] else 'NO '} {p['passo'][:44]:44s} {ms:>7s}"
              + ("" if p["ok"] else f"  atteso «{p['atteso']}», detto {p['detto']}"))
    correct_total = sum(p["ok"] for p in steps)
    saved_one = (TMP / "impostazioni.json").exists()
    print(f"\n{correct_total}/{len(steps)} passi giusti; file delle impostazioni {'SCRITTO' if saved_one else 'non toccato'}. "
          f"Dal tasto al primo suono (muto): mediana {statistics.median(times):.0f} ms, "
          f"p95 {sorted(times)[max(0, round(len(times) * 0.95) - 1)]:.0f} ms, massimo {max(times):.0f} ms")


if __name__ == "__main__":
    main()
