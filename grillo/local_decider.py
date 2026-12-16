# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Decider on the PC: which control to use for a goal, with a reranker (cross-encoder) in ONNX.

It is the "local jev" decided on 16/11/2026 and built on 20/11/2026: no screen text leaves the PC.
For each candidate the model gives a score (0..1) to "goal, control label". It chooses
only if the best is high enough (the threshold) and beats the second (the margin, in MODELS); otherwise it answers "none
of these" and the candidates go back to the brain, which chooses by number. A wrong click made with
confidence is worse than one more step.

The models are in modelli\\decisore\\<name>\\ (config.json, tokenizer.json, onnx\\<file>), see folder(). Apache-2.0
license. Measurements and the choice of model: tools/bench_local_decider.py (to try another model:
add it to MODELS and pass it with --models).
"""

import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from . import model_files

log = logging.getLogger("grillo.local_decider")

# name -> ONNX file inside <name>\onnx, threshold (minimum score of the best) and margin (by how much it must
# beat the second), tuned with the bench: zero wrong clicks, then more cases decided.
# On 20/11/2026 on the bench cases, with the rule on the words first (alone: 30/72 and 15/20):
# cross-encoder/mmarco-mMiniLMv2-L12-H384-v1 int8, 113 MB: 35/72 and 18/20, 0 errors, 73 ms;
# BAAI/bge-reranker-v2-m3 int8, 544 MB: 33/72 and 17/20, 0 errors, 555 ms (threshold 0.8): discarded.
MODELS = {
    "mmarco-mMiniLMv2-L12": ("model_qint8_avx512_vnni.onnx", 0.5, 0.1),
}
DEFAULT_VALUE = "mmarco-mMiniLMv2-L12"


def folder() -> Path:
    """modelli\\decisore: in the install or in the user's data (model_files.find), looked up when used; the install's
    one when neither has the whole model."""
    return (model_files.find("decisore") or model_files.folders()[0]) / "decisore"


class Reranker:
    """Pairs (question, text) -> score between 0 and 1."""

    def __init__(self, name: str = DEFAULT_VALUE, where: Path | None = None, threads: int = 0, max_token: int = 96):
        import onnxruntime
        from tokenizers import Tokenizer

        base = (where or folder()) / name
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
    choice: str | None   # the chosen id, or None: the brain decides
    score: float
    gap: float
    ms: float
    order: list[tuple[str, float]]  # the best ones, for the log and for the tests


_reranker: Reranker | None = None
_lock = threading.Lock()


def available(name: str | None = None) -> bool:
    name = name or model()
    return name in MODELS and (folder() / name / "onnx" / MODELS[name][0]).exists()


def model() -> str:
    try:
        from .settings import read

        return read("decider.local_model") or DEFAULT_VALUE
    except Exception:
        return DEFAULT_VALUE


def load() -> Reranker:
    """The model, loaded once (about 1-3 s): the first choice waits for it."""
    global _reranker
    with _lock:
        if _reranker is None or _reranker.name != model():
            t0 = time.perf_counter()
            _reranker = Reranker(model())
            log.info("Local decider %s loaded in %.1f s", _reranker.name, time.perf_counter() - t0)
        return _reranker


def prepare() -> None:
    """In the background, as soon as the assistant is ready: so the first click does not wait for the load."""
    if available():
        threading.Thread(target=lambda: _try(load), name="decisore-locale", daemon=True).start()


def _try(f) -> None:
    try:
        f()
    except Exception:
        log.exception("Local decider not loaded")


def choose(goal: str, options: dict[str, str], threshold: float | None = None, margin: float | None = None,
           reranker: Reranker | None = None) -> Choice:
    """options: id -> control label ("0": "none of these", which is not scored).
    threshold and margin: the ones tuned for the model, if not given."""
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
