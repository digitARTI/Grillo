# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Quanto ci mette una voce a dare il primo suono: Piper (neurale) contro la voce di Windows del lettore.

    .venv\\Scripts\\python tools\\bench_voci.py                      Windows e la voce Piper del .env
    .venv\\Scripts\\python tools\\bench_voci.py percorso\\voce.onnx    in più, un altro modello Piper

Non suona niente e non manda tasti: sintetizza in memoria le frasi tipiche del lettore (una lettera,
un pulsante, un focus, una frase lunga) e misura il tempo fino all'audio pronto, il silenzio che la
voce mette in testa (che il lettore taglia) e quanto dura l'audio. Per una frase sola il tempo fino
all'audio pronto è il ritardo che si aggiunge al primo suono.
"""

import os
import statistics
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402

from grillo import eventi  # noqa: E402,F401  COM multithread, come nel lettore
from grillo.config import CONFIG  # noqa: E402
from grillo.parlato import _NON_XML, _SOGLIA, Voce  # noqa: E402

FRASI = {
    "lettera": "c",
    "pulsante": "Invia, pulsante",
    "focus": "Urgente, casella di controllo, non selezionata",
    "riga": "Prezzi del mese, tabella, 3 righe, 3 colonne",
    "frase lunga": "La pagina contiene una navigazione con le voci Home e Contatti, un modulo per inviare un ordine "
                   "e una tabella con i prezzi di articoli come vite e dado.",
}
GIRI = 7


def _testa(pcm: np.ndarray, hz: int) -> float:
    """Millisecondi di silenzio all'inizio."""
    forti = np.flatnonzero(np.abs(pcm.astype(np.int32)) > _SOGLIA)
    return (forti[0] if len(forti) else len(pcm)) / hz * 1000


def misura(nome: str, sintetizza) -> None:
    """sintetizza(testo) -> (campioni int16, hz). Il primo giro scalda e non conta."""
    print(f"\n== {nome}")
    for etichetta, testo in FRASI.items():
        sintetizza(testo)
        tempi = []
        for _ in range(GIRI):
            t0 = time.perf_counter()
            pcm, hz = sintetizza(testo)
            tempi.append((time.perf_counter() - t0) * 1000)
        durata = len(pcm) / hz * 1000
        print(f"  {etichetta:12s} sintesi mediana {statistics.median(tempi):6.0f} ms (min {min(tempi):.0f}, max {max(tempi):.0f})"
              f"   silenzio in testa {_testa(pcm, hz):4.0f} ms   audio {durata / 1000:5.2f} s"
              f"   {statistics.median(tempi) / durata:4.2f} volte il tempo reale")


def windows():
    import pythoncom
    import win32com.client

    pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)
    voce = win32com.client.Dispatch("SAPI.SpVoice")
    scelta = Voce._scegli(None, win32com.client)
    if scelta is not None:
        voce.Voice = scelta
    for velocita in (3, 8):
        voce.Rate = velocita

        def sintetizza(testo: str):
            mem = win32com.client.Dispatch("SAPI.SpMemoryStream")
            voce.AudioOutputStream = mem
            voce.Speak(testo, _NON_XML)
            return np.frombuffer(bytes(mem.GetData()), dtype=np.int16), mem.Format.GetWaveFormatEx().SamplesPerSec

        misura(f"Windows: {voce.Voice.GetDescription()}, velocità {velocita}", sintetizza)


def piper(modello: str) -> None:
    from piper import PiperVoice, SynthesisConfig

    t0 = time.perf_counter()
    voce = PiperVoice.load(modello)
    print(f"\nPiper {os.path.basename(modello)}: caricato in {(time.perf_counter() - t0) * 1000:.0f} ms")
    for scala in (1.0, 0.6):  # length_scale: sotto 1 parla più veloce
        cfg = SynthesisConfig(length_scale=scala)

        def sintetizza(testo: str):
            pezzi = list(voce.synthesize(testo, syn_config=cfg))
            return np.concatenate([np.frombuffer(p.audio_int16_bytes, np.int16) for p in pezzi]), pezzi[0].sample_rate

        misura(f"Piper {os.path.basename(modello)}, durata x{scala}", sintetizza)


if __name__ == "__main__":
    windows()
    modelli = [str(CONFIG.models_dir / "piper" / (CONFIG.piper_voice + ".onnx"))] + sys.argv[1:]
    for m in modelli:
        if os.path.exists(m):
            piper(m)
        else:
            print(f"\nModello Piper non trovato: {m}")
