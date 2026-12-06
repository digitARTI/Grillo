# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Decisore sul PC: quale controllo usare per un obiettivo, con un reranker (cross-encoder) in ONNX.

È il «jev locale» deciso il 16/11/2026 e fatto il 20/11/2026: nessun testo dello schermo esce dal PC.
Per ogni candidato il modello dà un punteggio (0..1) a «obiettivo, etichetta del controllo». Sceglie
solo se il migliore è abbastanza alto (la soglia) e stacca il secondo (il margine, in MODELLI); se no risponde «nessuno
di questi» e i candidati tornano al cervello, che sceglie per numero. Un clic sbagliato fatto con
sicurezza è peggio di un passaggio in più.

I modelli stanno in modelli\\decisore\\<nome>\\ (config.json, tokenizer.json, onnx\\<file>). Licenza
Apache-2.0. Misure e scelta del modello: tools/bench_local_decider.py (per provare un altro modello:
aggiungerlo a MODELLI e passarlo con --modelli).
"""

import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("grillo.local_decider")

FOLDER = Path(__file__).resolve().parent.parent / "modelli" / "decisore"
# nome -> file ONNX dentro <nome>\onnx, soglia (punteggio minimo del migliore) e margine (di quanto deve
# battere il secondo), tarati con il banco: zero clic sbagliati, poi più casi decisi.
# Il 20/11/2026 sui casi del banco, con la regola sulle parole davanti (sola: 30/72 e 15/20):
#   cross-encoder/mmarco-mMiniLMv2-L12-H384-v1 int8, 113 MB: 35/72 e 18/20, 0 errori, 73 ms;
#   BAAI/bge-reranker-v2-m3 int8, 544 MB: 33/72 e 17/20, 0 errori, 555 ms (soglia 0,8): scartato.
MODELS = {
    "mmarco-mMiniLMv2-L12": ("model_qint8_avx512_vnni.onnx", 0.5, 0.1),
}
DEFAULT_VALUE = "mmarco-mMiniLMv2-L12"


class Reranker:
    """Coppie (domanda, testo) -> punteggio tra 0 e 1."""

    def __init__(self, name: str = DEFAULT_VALUE, folder: Path = FOLDER, threads: int = 0, max_token: int = 96):
        import onnxruntime
        from tokenizers import Tokenizer

        base = folder / name
        self.name = name
        self.tok = Tokenizer.from_file(str(base / "tokenizer.json"))
        self.tok.enable_truncation(max_token)
        self.pad = self.tok.token_to_id("<pad>")
        if self.pad is None:
            self.pad = 1
        self.tok.no_padding()
        options = onnxruntime.SessionOptions()
        options.enable_cpu_mem_arena = False
        if threads:
            options.intra_op_num_threads, options.inter_op_num_threads = threads, 1
        self.file, self.threshold, self.margin = MODELS[name]
        self.onnx_session = onnxruntime.InferenceSession(str(base / "onnx" / self.file), sess_options=options,
                                                 providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.onnx_session.get_inputs()}

    def __call__(self, question: str, texts: list[str], lotto: int = 16):
        import numpy as np

        out = []
        for i in range(0, len(texts), lotto):
            enc = self.tok.encode_batch([(question, t) for t in texts[i:i + lotto]])
            n = max(len(e.ids) for e in enc)
            ids = np.full((len(enc), n), self.pad, np.int64)
            mask = np.zeros((len(enc), n), np.int64)
            for j, e in enumerate(enc):
                ids[j, :len(e.ids)] = e.ids
                mask[j, :len(e.ids)] = 1
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self.inputs:
                feed["token_type_ids"] = np.zeros_like(ids)
            logit = self.onnx_session.run(None, feed)[0].reshape(len(enc), -1)[:, 0]
            out.append(1 / (1 + np.exp(-logit)))
        return np.concatenate(out) if out else np.zeros(0)


@dataclass
class Choice:
    choice: str | None   # l'id scelto, o None: decide il cervello
    score: float
    gap: float
    ms: float
    order: list[tuple[str, float]]  # i migliori, per il diario e per le prove


_reranker: Reranker | None = None
_lock = threading.Lock()


def available(name: str | None = None) -> bool:
    name = name or model()
    return name in MODELS and (FOLDER / name / "onnx" / MODELS[name][0]).exists()


def model() -> str:
    try:
        from .settings import read

        return read("decisore.modello_locale") or DEFAULT_VALUE
    except Exception:
        return DEFAULT_VALUE


def load() -> Reranker:
    """Il modello, caricato una volta (circa 1-3 s): la prima scelta lo aspetta."""
    global _reranker
    with _lock:
        if _reranker is None or _reranker.name != model():
            t0 = time.perf_counter()
            _reranker = Reranker(model())
            log.info("Decisore locale %s caricato in %.1f s", _reranker.name, time.perf_counter() - t0)
        return _reranker


def prepare() -> None:
    """In sottofondo, appena l'assistente è pronto: così il primo clic non aspetta il caricamento."""
    if available():
        threading.Thread(target=lambda: _try(load), name="decisore-locale", daemon=True).start()


def _try(f) -> None:
    try:
        f()
    except Exception:
        log.exception("Decisore locale non caricato")


def choose(goal: str, options: dict[str, str], threshold: float | None = None, margin: float | None = None,
           reranker: Reranker | None = None) -> Choice:
    """opzioni: id -> etichetta del controllo («0»: «nessuno di questi», che non si punteggia).
    soglia e margine: quelli tarati per il modello, se non detti."""
    t0 = time.perf_counter()
    ids = [k for k in options if k != "0"]
    if not ids:
        return Choice(None, 0.0, 0.0, 0.0, [])
    r = reranker or load()
    threshold = r.threshold if threshold is None else threshold
    margin = r.margin if margin is None else margin
    p = r(goal, [options[k] for k in ids])
    order = sorted(zip(ids, (float(x) for x in p)), key=lambda c: -c[1])
    first = order[0][1]
    gap = first - (order[1][1] if len(order) > 1 else 0.0)
    choice = order[0][0] if first >= threshold and gap >= margin else None
    return Choice(choice, first, gap, (time.perf_counter() - t0) * 1000, order[:5])
