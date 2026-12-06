# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""How long a voice takes to give the first sound: Piper (neural) against the reader's Windows voice.

    .venv\\Scripts\\python tools\\bench_voices.py                      Windows and the Piper voice from .env
    .venv\\Scripts\\python tools\\bench_voices.py path\\voice.onnx      plus another Piper model

It plays nothing and sends no keys: it synthesizes in memory the reader's typical sentences (a letter,
a button, a focus, a long sentence) and measures the time until the audio is ready, the silence the
voice puts at the head (which the reader cuts) and how long the audio lasts. For a single sentence the time until the
audio is ready is the delay added to the first sound.
"""

import os
import statistics
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402

from grillo import events  # noqa: E402,F401  multithreaded COM, as in the reader
from grillo.config import CONFIG  # noqa: E402
from grillo.speech import _NON_XML, _THRESHOLD, Speaker  # noqa: E402

PHRASES = {
    "lettera": "c",
    "pulsante": "Invia, pulsante",
    "focus": "Urgente, casella di controllo, non selezionata",
    "riga": "Prezzi del mese, tabella, 3 righe, 3 colonne",
    "frase lunga": "La pagina contiene una navigazione con le voci Home e Contatti, un modulo per inviare un ordine "
                   "e una tabella con i prezzi di articoli come vite e dado.",
}
ROUNDS = 7


def _head(pcm: np.ndarray, hz: int) -> float:
    """Milliseconds of silence at the start."""
    loud = np.flatnonzero(np.abs(pcm.astype(np.int32)) > _THRESHOLD)
    return (loud[0] if len(loud) else len(pcm)) / hz * 1000


def measure(name: str, synthesize) -> None:
    """synthesize(text) -> (int16 samples, Hz). The first round warms up and does not count."""
    print(f"\n== {name}")
    for label, text in PHRASES.items():
        synthesize(text)
        times = []
        for _ in range(ROUNDS):
            t0 = time.perf_counter()
            pcm, hz = synthesize(text)
            times.append((time.perf_counter() - t0) * 1000)
        duration = len(pcm) / hz * 1000
        print(f"  {label:12s} sintesi mediana {statistics.median(times):6.0f} ms (min {min(times):.0f}, max {max(times):.0f})"
              f"   silenzio in testa {_head(pcm, hz):4.0f} ms   audio {duration / 1000:5.2f} s"
              f"   {statistics.median(times) / duration:4.2f} volte il tempo reale")


def windows():
    import pythoncom
    import win32com.client

    pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)
    voice = win32com.client.Dispatch("SAPI.SpVoice")
    choice = Speaker._choose(None, win32com.client)
    if choice is not None:
        voice.Voice = choice
    for speed in (3, 8):
        voice.Rate = speed

        def synthesize(text: str):
            mem = win32com.client.Dispatch("SAPI.SpMemoryStream")
            voice.AudioOutputStream = mem
            voice.Speak(text, _NON_XML)
            return np.frombuffer(bytes(mem.GetData()), dtype=np.int16), mem.Format.GetWaveFormatEx().SamplesPerSec

        measure(f"Windows: {voice.Voice.GetDescription()}, velocità {speed}", synthesize)


def piper(model: str) -> None:
    from piper import PiperVoice, SynthesisConfig

    t0 = time.perf_counter()
    voice = PiperVoice.load(model)
    print(f"\nPiper {os.path.basename(model)}: caricato in {(time.perf_counter() - t0) * 1000:.0f} ms")
    for scale in (1.0, 0.6):  # length_scale: below 1 it talks faster
        cfg = SynthesisConfig(length_scale=scale)

        def synthesize(text: str):
            chunks = list(voice.synthesize(text, syn_config=cfg))
            return np.concatenate([np.frombuffer(p.audio_int16_bytes, np.int16) for p in chunks]), chunks[0].sample_rate

        measure(f"Piper {os.path.basename(model)}, durata x{scale}", synthesize)


if __name__ == "__main__":
    windows()
    models = [str(CONFIG.models_dir / "piper" / (CONFIG.piper_voice + ".onnx"))] + sys.argv[1:]
    for m in models:
        if os.path.exists(m):
            piper(m)
        else:
            print(f"\nModello Piper non trovato: {m}")
