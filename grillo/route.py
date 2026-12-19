# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Reader commands said aloud to the assistant: "leggi il titolo" ("read the title"), "dove sono" ("where am I"), "che ore sono" ("what time is it").

Two steps, and when in doubt the sentence goes to the brain (a wrong command executed with confidence is
worse than a second of waiting):

1. a fixed, narrow grammar: the cleaned-up sentence is exactly one of the known ones;
2. the local classifier (multilingual-e5-small, MIT license, in modelli\\classificatore, see folder()): the
   sentence said in one's own words ("mi dici in che finestra sono?" / "can you tell me which window I am in?") is compared by meaning
   with the examples of each command and with those of the requests for the assistant. It becomes a command
   only if:
   - it is close to one of its examples (THRESHOLD) and not closer to a request for the assistant (MARGIN);
   - each of its content words is in the examples of that command (the stem, the first 5 letters):
     similarity alone does not tell "rallenta" ("slow down") from "rallenta il video" ("slow down the video"), or "riassumi" ("summarize") from
     "riassumi la riunione di ieri" ("summarize yesterday's meeting");
   - it does not contain an action verb (select, copy, open...) that the command does not use;
   - it has at least one content word: "dimmi dove sono" ("tell me where I am") is decided by the grammar alone.
   The command is chosen among those that pass these checks. Measurements in tools/bench_route.py.

The classifier is loaded in the background in the assistant's process (prepare()); until it
is there only the grammar counts. Without the model, or turned off in the settings, only the grammar counts.
"""

import functools
import logging
import re
import threading
import time
from pathlib import Path

from . import model_files
from .i18n import current_language
from .languages import profile
from .private_log import said

log = logging.getLogger("grillo.route")

# --- 1. fixed grammar ------------------------------------------------------------------------

# The phrases, the neutral words, the action verbs and the examples are those of the language (grillo/languages):
# command_phrases is the whole sentence (after cleaning) -> reader method (reader.COMMANDS).
_ACCENTS = str.maketrans("àáèéìíòóùú", "aaeeiioouu")


@functools.lru_cache(maxsize=None)
def _grammar(language: str) -> tuple[dict[str, str], re.Pattern]:
    """(sentence -> command, the call words to remove at the start and end) of a language. The call
    words are simple, already cleaned words: they go into the expression as they are."""
    p = profile(language)
    by_phrase = {f: command for phrases, command in p.command_phrases.items() for f in phrases.split("|")}
    callbacks = re.compile(r"^(?:(?:" + "|".join(p.fillers) + r")\s+)+|"
                          r"(?:\s+(?:" + "|".join(p.trailing_fillers) + r"))+$")
    return by_phrase, callbacks


def _clean(text: str) -> str:
    """Lowercase, no punctuation, no "Grillo", "please", "um" at the start or end."""
    text = re.sub(r"[^\w\s']", " ", text.lower()).replace("'", " ")
    return _grammar(current_language())[1].sub("", " ".join(text.split())).strip()


def phrase(text: str) -> str:
    """The sentence as the grammar compares it: _clean() and no accents. Also for the closing and stopping
    phrases of the conversation (conversation.py)."""
    return _clean(text).translate(_ACCENTS)


def grammar(text: str) -> str | None:
    return _grammar(current_language())[0].get(phrase(text))


# --- 2. local classifier ---------------------------------------------------------------------

BRAIN = "cervello"
_MODEL = Path("classificatore") / "multilingual-e5-small"
MODEL_FILE = "model_qint8_avx512_vnni.onnx"
THRESHOLD = 0.85   # minimum similarity with an example of the command
MARGIN = 0.0   # by how much it must beat the most similar request for the assistant


def folder() -> Path:
    """The model's folder: in the install or in the user's data (model_files.find), looked up when used; the install's
    one when neither has it whole."""
    return (model_files.find("classificatore") or model_files.folders()[0]) / _MODEL


def examples_of(language: str | None = None) -> dict[str, list[str]]:
    """Examples per command, said the way a person would say them (Whisper writes without reliable punctuation),
    and last the requests for the assistant: they are many and varied on purpose, they are what keeps the field tight."""
    p = profile(language)
    return {**p.command_examples, BRAIN: p.assistant_examples}


class Embedding:
    """The model: sentences -> normalized vectors (mean over tokens, as e5 wants, with "query: ")."""

    def __init__(self, where: Path | None = None, file: str = MODEL_FILE, threads: int = 0):
        import onnxruntime
        from tokenizers import Tokenizer

        where = where or folder()
        self.tok = Tokenizer.from_file(str(where / "onnx" / "tokenizer.json"))
        self.tok.enable_truncation(64)
        self.pad = self.tok.token_to_id("<pad>") or 1
        options = onnxruntime.SessionOptions()
        options.enable_cpu_mem_arena = False  # 16 MB less, same speed (measured)
        if threads:
            options.intra_op_num_threads, options.inter_op_num_threads = threads, 1
        self.onnx_session = onnxruntime.InferenceSession(str(where / "onnx" / file), sess_options=options,
                                                 providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.onnx_session.get_inputs()}

    def __call__(self, phrases: list[str]):
        import numpy as np

        out = []
        for i in range(0, len(phrases), 32):
            enc = self.tok.encode_batch(["query: " + f for f in phrases[i:i + 32]])
            n = max(len(e.ids) for e in enc)
            ids = np.full((len(enc), n), self.pad, np.int64)
            mask = np.zeros((len(enc), n), np.int64)
            for j, e in enumerate(enc):
                ids[j, :len(e.ids)] = e.ids
                mask[j, :len(e.ids)] = 1
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self.inputs:
                feed["token_type_ids"] = np.zeros_like(ids)
            states = self.onnx_session.run(None, feed)[0]
            v = (states * mask[..., None]).sum(1) / mask.sum(1, keepdims=True)
            out.append(v / np.linalg.norm(v, axis=1, keepdims=True))
        return np.concatenate(out)


def _words(text: str) -> list[str]:
    return _clean(text).translate(_ACCENTS).split()


def content(text: str) -> list[str]:
    """The words that say what is being talked about (not the neutral ones of the language)."""
    neutral = profile().stopwords
    return [w for w in _words(text) if w not in neutral and len(w) > 1]


class Classifier:
    def __init__(self, embedding: Embedding, examples: dict[str, list[str]] | None = None,
                 threshold: float = THRESHOLD, margin: float = MARGIN):
        p = profile()
        examples = examples_of() if examples is None else examples
        self.embedding, self.threshold, self.margin = embedding, threshold, margin
        self.examples = examples
        # STEM: the letters that count to say that a word is in the examples (it: 5, so "lentamente" and
        # "lento" do not match). ACTIONS: the verbs that ask to do something (select, copy, open...).
        self.root, self.actions = p.stem_length, p.action_verbs
        self.classes = [c for c, listing in examples.items() for _ in listing]
        self.vectors = embedding([_clean(f) for listing in examples.values() for f in listing])
        # For each command: the stems of the content words of its examples, and the whole words.
        self.roots = {c: {w[:self.root] for f in listing for w in content(f)} for c, listing in examples.items()}
        self.words = {c: {w for f in listing for w in _words(f)} for c, listing in examples.items()}

    def scores(self, text: str, vector=None) -> dict[str, float]:
        """For each class, the similarity with its closest example."""
        v = self.embedding([_clean(text)])[0] if vector is None else vector
        sim = self.vectors @ v
        out: dict[str, float] = {}
        for c, s in zip(self.classes, sim):
            if s > out.get(c, -1.0):
                out[c] = float(s)
        return out

    def is_allowed(self, text: str, command: str) -> bool:
        """The words of the sentence are all in the command's examples, and there is no action it does not use."""
        if any(w in self.actions and w not in self.words[command] for w in _words(text)):
            return False
        return all(w[:self.root] in self.roots[command] for w in content(text))

    def decide(self, scores: dict[str, float], text: str) -> str | None:
        if not content(text):
            return None  # only neutral words: similarity is not enough to say which command
        candidates = [c for c in scores if c != BRAIN and self.is_allowed(text, c)]
        if not candidates:
            return None
        best = max(candidates, key=scores.get)
        s = scores[best]
        if s >= self.threshold and s - scores.get(BRAIN, -1.0) >= self.margin:
            return best
        return None

    def __call__(self, text: str) -> str | None:
        return self.decide(self.scores(text), text)


# --- together ----------------------------------------------------------------------------------------

_classifier: Classifier | None = None


def prepare(wait: bool = False) -> None:
    """Loads the classifier in a separate thread (in the assistant's process)."""
    def load() -> None:
        global _classifier
        try:
            from .settings import read

            if not read("smart.classifier"):
                log.info("Spoken-command classifier: turned off in the settings")
                return
            where = folder()
            if not (where / "onnx" / MODEL_FILE).exists():
                log.info("Spoken-command classifier: model missing (%s), only the grammar applies", where)
                return
            t0 = time.perf_counter()
            _classifier = Classifier(Embedding(where), threshold=read("smart.command_threshold"))
            log.info("Spoken-command classifier ready in %.1f s (%d examples)", time.perf_counter() - t0,
                     len(_classifier.classes))
        except Exception:
            log.exception("Spoken-command classifier not available: only the grammar applies")

    t = threading.Thread(target=load, name="classificatore", daemon=True)
    t.start()
    if wait:
        t.join()


def command(text: str) -> str | None:
    """The reader command if the sentence is one (grammar, then classifier), otherwise None: it goes to the brain."""
    found_item = grammar(text)
    if found_item or _classifier is None:
        return found_item
    t0 = time.perf_counter()
    p = _classifier.scores(text)
    found_item = _classifier.decide(p, text)
    best = max((c for c in p if c != BRAIN), key=p.get)
    log.info('Classifier: "%s" -> %s (%s %.3f, brain %.3f, %.0f ms)', said(text), found_item or BRAIN,
             best, p[best], p.get(BRAIN, 0), (time.perf_counter() - t0) * 1000)
    return found_item
