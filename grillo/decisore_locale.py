# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Decisore sul PC: quale controllo usare per un obiettivo, con un reranker (cross-encoder) in ONNX.

È il «jev locale» deciso il 16/11/2026 e fatto il 20/11/2026: nessun testo dello schermo esce dal PC.
Per ogni candidato il modello dà un punteggio (0..1) a «obiettivo, etichetta del controllo». Sceglie
solo se il migliore è abbastanza alto (la soglia) e stacca il secondo (il margine, in MODELLI); se no risponde «nessuno
di questi» e i candidati tornano al cervello, che sceglie per numero. Un clic sbagliato fatto con
sicurezza è peggio di un passaggio in più.

I modelli stanno in modelli\\decisore\\<nome>\\ (config.json, tokenizer.json, onnx\\<file>). Licenza
Apache-2.0. Misure e scelta del modello: tools/bench_decisore_locale.py (per provare un altro modello:
aggiungerlo a MODELLI e passarlo con --modelli).
"""

import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("grillo.decisore_locale")

CARTELLA = Path(__file__).resolve().parent.parent / "modelli" / "decisore"
# nome -> file ONNX dentro <nome>\onnx, soglia (punteggio minimo del migliore) e margine (di quanto deve
# battere il secondo), tarati con il banco: zero clic sbagliati, poi più casi decisi.
# Il 20/11/2026 sui casi del banco, con la regola sulle parole davanti (sola: 30/72 e 15/20):
#   cross-encoder/mmarco-mMiniLMv2-L12-H384-v1 int8, 113 MB: 35/72 e 18/20, 0 errori, 73 ms;
#   BAAI/bge-reranker-v2-m3 int8, 544 MB: 33/72 e 17/20, 0 errori, 555 ms (soglia 0,8): scartato.
MODELLI = {
    "mmarco-mMiniLMv2-L12": ("model_qint8_avx512_vnni.onnx", 0.5, 0.1),
}
PREDEFINITO = "mmarco-mMiniLMv2-L12"


class Reranker:
    """Coppie (domanda, testo) -> punteggio tra 0 e 1."""

    def __init__(self, nome: str = PREDEFINITO, cartella: Path = CARTELLA, fili: int = 0, max_token: int = 96):
        import onnxruntime
        from tokenizers import Tokenizer

        base = cartella / nome
        self.nome = nome
        self.tok = Tokenizer.from_file(str(base / "tokenizer.json"))
        self.tok.enable_truncation(max_token)
        self.pad = self.tok.token_to_id("<pad>")
        if self.pad is None:
            self.pad = 1
        self.tok.no_padding()
        opzioni = onnxruntime.SessionOptions()
        opzioni.enable_cpu_mem_arena = False
        if fili:
            opzioni.intra_op_num_threads, opzioni.inter_op_num_threads = fili, 1
        self.file, self.soglia, self.margine = MODELLI[nome]
        self.sess = onnxruntime.InferenceSession(str(base / "onnx" / self.file), sess_options=opzioni,
                                                 providers=["CPUExecutionProvider"])
        self.ingressi = {i.name for i in self.sess.get_inputs()}

    def __call__(self, domanda: str, testi: list[str], lotto: int = 16):
        import numpy as np

        out = []
        for i in range(0, len(testi), lotto):
            enc = self.tok.encode_batch([(domanda, t) for t in testi[i:i + lotto]])
            n = max(len(e.ids) for e in enc)
            ids = np.full((len(enc), n), self.pad, np.int64)
            maschera = np.zeros((len(enc), n), np.int64)
            for j, e in enumerate(enc):
                ids[j, :len(e.ids)] = e.ids
                maschera[j, :len(e.ids)] = 1
            feed = {"input_ids": ids, "attention_mask": maschera}
            if "token_type_ids" in self.ingressi:
                feed["token_type_ids"] = np.zeros_like(ids)
            logit = self.sess.run(None, feed)[0].reshape(len(enc), -1)[:, 0]
            out.append(1 / (1 + np.exp(-logit)))
        return np.concatenate(out) if out else np.zeros(0)


@dataclass
class Scelta:
    scelta: str | None   # l'id scelto, o None: decide il cervello
    punteggio: float
    distacco: float
    ms: float
    ordine: list[tuple[str, float]]  # i migliori, per il diario e per le prove


_reranker: Reranker | None = None
_lock = threading.Lock()


def disponibile(nome: str | None = None) -> bool:
    nome = nome or modello()
    return nome in MODELLI and (CARTELLA / nome / "onnx" / MODELLI[nome][0]).exists()


def modello() -> str:
    try:
        from .impostazioni import leggi

        return leggi("decisore.modello_locale") or PREDEFINITO
    except Exception:
        return PREDEFINITO


def carica() -> Reranker:
    """Il modello, caricato una volta (circa 1-3 s): la prima scelta lo aspetta."""
    global _reranker
    with _lock:
        if _reranker is None or _reranker.nome != modello():
            t0 = time.perf_counter()
            _reranker = Reranker(modello())
            log.info("Decisore locale %s caricato in %.1f s", _reranker.nome, time.perf_counter() - t0)
        return _reranker


def prepara() -> None:
    """In sottofondo, appena l'assistente è pronto: così il primo clic non aspetta il caricamento."""
    if disponibile():
        threading.Thread(target=lambda: _prova(carica), name="decisore-locale", daemon=True).start()


def _prova(f) -> None:
    try:
        f()
    except Exception:
        log.exception("Decisore locale non caricato")


def scegli(obiettivo: str, opzioni: dict[str, str], soglia: float | None = None, margine: float | None = None,
           reranker: Reranker | None = None) -> Scelta:
    """opzioni: id -> etichetta del controllo («0»: «nessuno di questi», che non si punteggia).
    soglia e margine: quelli tarati per il modello, se non detti."""
    t0 = time.perf_counter()
    ids = [k for k in opzioni if k != "0"]
    if not ids:
        return Scelta(None, 0.0, 0.0, 0.0, [])
    r = reranker or carica()
    soglia = r.soglia if soglia is None else soglia
    margine = r.margine if margine is None else margine
    p = r(obiettivo, [opzioni[k] for k in ids])
    ordine = sorted(zip(ids, (float(x) for x in p)), key=lambda c: -c[1])
    primo = ordine[0][1]
    distacco = primo - (ordine[1][1] if len(ordine) > 1 else 0.0)
    scelta = ordine[0][0] if primo >= soglia and distacco >= margine else None
    return Scelta(scelta, primo, distacco, (time.perf_counter() - t0) * 1000, ordine[:5])
