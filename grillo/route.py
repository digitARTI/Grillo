# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Comandi del lettore detti a voce all'assistente: «leggi il titolo», «dove sono», «che ore sono».

Due passi, e nel dubbio la frase va al cervello (un comando sbagliato eseguito con sicurezza è
peggio di un secondo di attesa):

1. una grammatica fissa e stretta: la frase, ripulita, è proprio una di quelle note;
2. il classificatore locale (multilingual-e5-small, licenza MIT, in modelli\\classificatore): la
   frase detta con parole proprie («mi dici in che finestra sono?») si confronta per significato
   con gli esempi di ogni comando e con quelli delle richieste per l'assistente. Diventa un comando
   solo se:
   - è vicina a un suo esempio (SOGLIA) e non più vicina a una richiesta per l'assistente (MARGINE);
   - ogni sua parola di contenuto c'è negli esempi di quel comando (la radice, le prime 5 lettere):
     la somiglianza da sola non distingue «rallenta» da «rallenta il video», o «riassumi» da
     «riassumi la riunione di ieri»;
   - non contiene un verbo d'azione (seleziona, copia, apri...) che quel comando non usa;
   - ha almeno una parola di contenuto: «dimmi dove sono» lo decide solo la grammatica.
   Il comando si sceglie tra quelli che passano questi controlli. Misure in tools/bench_route.py.

Il classificatore si carica in sottofondo nel processo dell'assistente (prepara()); finché non
c'è vale solo la grammatica. Senza il modello, o spento nelle impostazioni, vale solo la grammatica.
"""

import functools
import logging
import re
import threading
import time
from pathlib import Path

from .i18n import current_language
from .languages import profile

log = logging.getLogger("grillo.route")

# --- 1. grammatica fissa ------------------------------------------------------------------------

# Le frasi, le parole neutre, i verbi d'azione e gli esempi sono quelli della lingua (grillo/languages):
# command_phrases è la frase intera (dopo la pulizia) -> metodo del lettore (lettore.COMANDI).
_ACCENTS = str.maketrans("àáèéìíòóùú", "aaeeiioouu")


@functools.lru_cache(maxsize=None)
def _grammar(language: str) -> tuple[dict[str, str], re.Pattern]:
    """(frase -> comando, le parole di richiamo da togliere all'inizio e alla fine) di una lingua. Le parole
    di richiamo sono parole semplici, già pulite: entrano nell'espressione così come sono."""
    p = profile(language)
    by_phrase = {f: command for phrases, command in p.command_phrases.items() for f in phrases.split("|")}
    callbacks = re.compile(r"^(?:(?:" + "|".join(p.fillers) + r")\s+)+|"
                          r"(?:\s+(?:" + "|".join(p.trailing_fillers) + r"))+$")
    return by_phrase, callbacks


def _clean(text: str) -> str:
    """Minuscole, niente punteggiatura, niente «Grillo», «per favore», «ehm» all'inizio o alla fine."""
    text = re.sub(r"[^\w\s']", " ", text.lower()).replace("'", " ")
    return _grammar(current_language())[1].sub("", " ".join(text.split())).strip()


def grammar(text: str) -> str | None:
    return _grammar(current_language())[0].get(_clean(text).translate(_ACCENTS))


# --- 2. classificatore locale ---------------------------------------------------------------------

BRAIN = "cervello"
FOLDER = Path(__file__).resolve().parent.parent / "modelli" / "classificatore" / "multilingual-e5-small"
MODEL_FILE = "model_qint8_avx512_vnni.onnx"
THRESHOLD = 0.85   # somiglianza minima con un esempio del comando
MARGIN = 0.0   # di quanto deve battere la richiesta per l'assistente più simile


def examples_of(language: str | None = None) -> dict[str, list[str]]:
    """Esempi per comando, detti come li direbbe una persona (Whisper scrive senza punteggiatura sicura),
    e per ultime le richieste per l'assistente: sono tante e varie apposta, sono loro a tenere stretto il campo."""
    p = profile(language)
    return {**p.command_examples, BRAIN: p.assistant_examples}


class Embedding:
    """Il modello: frasi -> vettori normalizzati (media sui token, come vuole e5, con «query: »)."""

    def __init__(self, folder: Path = FOLDER, file: str = MODEL_FILE, threads: int = 0):
        import onnxruntime
        from tokenizers import Tokenizer

        self.tok = Tokenizer.from_file(str(folder / "onnx" / "tokenizer.json"))
        self.tok.enable_truncation(64)
        self.pad = self.tok.token_to_id("<pad>") or 1
        options = onnxruntime.SessionOptions()
        options.enable_cpu_mem_arena = False  # 16 MB in meno, stessa velocità (misurato)
        if threads:
            options.intra_op_num_threads, options.inter_op_num_threads = threads, 1
        self.onnx_session = onnxruntime.InferenceSession(str(folder / "onnx" / file), sess_options=options,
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
    """Le parole che dicono di che cosa si parla (non quelle neutre della lingua)."""
    neutral = profile().stopwords
    return [w for w in _words(text) if w not in neutral and len(w) > 1]


class Classifier:
    def __init__(self, embedding: Embedding, examples: dict[str, list[str]] | None = None,
                 threshold: float = THRESHOLD, margin: float = MARGIN):
        p = profile()
        examples = examples_of() if examples is None else examples
        self.embedding, self.threshold, self.margin = embedding, threshold, margin
        self.examples = examples
        # RADICE: le lettere che contano per dire che una parola c'è negli esempi (it: 5, «lentamente» e
        # «lento» no). AZIONI: i verbi che chiedono di fare qualcosa (seleziona, copia, apri...).
        self.root, self.actions = p.stem_length, p.action_verbs
        self.classes = [c for c, listing in examples.items() for _ in listing]
        self.vectors = embedding([_clean(f) for listing in examples.values() for f in listing])
        # Per ogni comando: le radici delle parole di contenuto dei suoi esempi, e le parole intere.
        self.roots = {c: {w[:self.root] for f in listing for w in content(f)} for c, listing in examples.items()}
        self.words = {c: {w for f in listing for w in _words(f)} for c, listing in examples.items()}

    def scores(self, text: str, vector=None) -> dict[str, float]:
        """Per ogni classe, la somiglianza con il suo esempio più vicino."""
        v = self.embedding([_clean(text)])[0] if vector is None else vector
        sim = self.vectors @ v
        out: dict[str, float] = {}
        for c, s in zip(self.classes, sim):
            if s > out.get(c, -1.0):
                out[c] = float(s)
        return out

    def is_allowed(self, text: str, command: str) -> bool:
        """Le parole della frase stanno tutte negli esempi del comando, e non c'è un'azione che non usa."""
        if any(w in self.actions and w not in self.words[command] for w in _words(text)):
            return False
        return all(w[:self.root] in self.roots[command] for w in content(text))

    def decide(self, scores: dict[str, float], text: str) -> str | None:
        if not content(text):
            return None  # solo parole neutre: la somiglianza non basta a dire quale comando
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


# --- insieme ----------------------------------------------------------------------------------------

_classifier: Classifier | None = None


def prepare(wait: bool = False) -> None:
    """Carica il classificatore in un thread a parte (nel processo dell'assistente)."""
    def load() -> None:
        global _classifier
        try:
            from .settings import read

            if not read("intelligenti.classificatore"):
                log.info("Classificatore dei comandi detti: spento nelle impostazioni")
                return
            if not (FOLDER / "onnx" / MODEL_FILE).exists():
                log.info("Classificatore dei comandi detti: modello assente (%s), vale solo la grammatica", FOLDER)
                return
            t0 = time.perf_counter()
            _classifier = Classifier(Embedding(), threshold=read("intelligenti.soglia_comandi"))
            log.info("Classificatore dei comandi detti pronto in %.1f s (%d esempi)", time.perf_counter() - t0,
                     len(_classifier.classes))
        except Exception:
            log.exception("Classificatore dei comandi detti non disponibile: vale solo la grammatica")

    t = threading.Thread(target=load, name="classificatore", daemon=True)
    t.start()
    if wait:
        t.join()


def command(text: str) -> str | None:
    """Il comando del lettore se la frase lo è (grammatica, poi classificatore), se no None: va al cervello."""
    found_item = grammar(text)
    if found_item or _classifier is None:
        return found_item
    t0 = time.perf_counter()
    p = _classifier.scores(text)
    found_item = _classifier.decide(p, text)
    best = max((c for c in p if c != BRAIN), key=p.get)
    log.info("Classificatore: «%s» -> %s (%s %.3f, cervello %.3f, %.0f ms)", text[:80], found_item or BRAIN,
             best, p[best], p.get(BRAIN, 0), (time.perf_counter() - t0) * 1000)
    return found_item
