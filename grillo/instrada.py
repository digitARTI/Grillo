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
   Il comando si sceglie tra quelli che passano questi controlli. Misure in tools/bench_instrada.py.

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

log = logging.getLogger("grillo.instrada")

# --- 1. grammatica fissa ------------------------------------------------------------------------

# Le frasi, le parole neutre, i verbi d'azione e gli esempi sono quelli della lingua (grillo/languages):
# command_phrases è la frase intera (dopo la pulizia) -> metodo del lettore (lettore.COMANDI).
_ACCENTI = str.maketrans("àáèéìíòóùú", "aaeeiioouu")


@functools.lru_cache(maxsize=None)
def _grammatica(lingua: str) -> tuple[dict[str, str], re.Pattern]:
    """(frase -> comando, le parole di richiamo da togliere all'inizio e alla fine) di una lingua. Le parole
    di richiamo sono parole semplici, già pulite: entrano nell'espressione così come sono."""
    p = profile(lingua)
    per_frase = {f: comando for frasi, comando in p.command_phrases.items() for f in frasi.split("|")}
    richiami = re.compile(r"^(?:(?:" + "|".join(p.fillers) + r")\s+)+|"
                          r"(?:\s+(?:" + "|".join(p.trailing_fillers) + r"))+$")
    return per_frase, richiami


def _pulisci(testo: str) -> str:
    """Minuscole, niente punteggiatura, niente «Grillo», «per favore», «ehm» all'inizio o alla fine."""
    testo = re.sub(r"[^\w\s']", " ", testo.lower()).replace("'", " ")
    return _grammatica(current_language())[1].sub("", " ".join(testo.split())).strip()


def grammatica(testo: str) -> str | None:
    return _grammatica(current_language())[0].get(_pulisci(testo).translate(_ACCENTI))


# --- 2. classificatore locale ---------------------------------------------------------------------

CERVELLO = "cervello"
CARTELLA = Path(__file__).resolve().parent.parent / "modelli" / "classificatore" / "multilingual-e5-small"
FILE_MODELLO = "model_qint8_avx512_vnni.onnx"
SOGLIA = 0.85   # somiglianza minima con un esempio del comando
MARGINE = 0.0   # di quanto deve battere la richiesta per l'assistente più simile


def esempi_di(lingua: str | None = None) -> dict[str, list[str]]:
    """Esempi per comando, detti come li direbbe una persona (Whisper scrive senza punteggiatura sicura),
    e per ultime le richieste per l'assistente: sono tante e varie apposta, sono loro a tenere stretto il campo."""
    p = profile(lingua)
    return {**p.command_examples, CERVELLO: p.assistant_examples}


class Embedding:
    """Il modello: frasi -> vettori normalizzati (media sui token, come vuole e5, con «query: »)."""

    def __init__(self, cartella: Path = CARTELLA, file: str = FILE_MODELLO, fili: int = 0):
        import onnxruntime
        from tokenizers import Tokenizer

        self.tok = Tokenizer.from_file(str(cartella / "onnx" / "tokenizer.json"))
        self.tok.enable_truncation(64)
        self.pad = self.tok.token_to_id("<pad>") or 1
        opzioni = onnxruntime.SessionOptions()
        opzioni.enable_cpu_mem_arena = False  # 16 MB in meno, stessa velocità (misurato)
        if fili:
            opzioni.intra_op_num_threads, opzioni.inter_op_num_threads = fili, 1
        self.sess = onnxruntime.InferenceSession(str(cartella / "onnx" / file), sess_options=opzioni,
                                                 providers=["CPUExecutionProvider"])
        self.ingressi = {i.name for i in self.sess.get_inputs()}

    def __call__(self, frasi: list[str]):
        import numpy as np

        out = []
        for i in range(0, len(frasi), 32):
            enc = self.tok.encode_batch(["query: " + f for f in frasi[i:i + 32]])
            n = max(len(e.ids) for e in enc)
            ids = np.full((len(enc), n), self.pad, np.int64)
            maschera = np.zeros((len(enc), n), np.int64)
            for j, e in enumerate(enc):
                ids[j, :len(e.ids)] = e.ids
                maschera[j, :len(e.ids)] = 1
            feed = {"input_ids": ids, "attention_mask": maschera}
            if "token_type_ids" in self.ingressi:
                feed["token_type_ids"] = np.zeros_like(ids)
            stati = self.sess.run(None, feed)[0]
            v = (stati * maschera[..., None]).sum(1) / maschera.sum(1, keepdims=True)
            out.append(v / np.linalg.norm(v, axis=1, keepdims=True))
        return np.concatenate(out)


def _parole(testo: str) -> list[str]:
    return _pulisci(testo).translate(_ACCENTI).split()


def contenuto(testo: str) -> list[str]:
    """Le parole che dicono di che cosa si parla (non quelle neutre della lingua)."""
    neutre = profile().stopwords
    return [w for w in _parole(testo) if w not in neutre and len(w) > 1]


class Classificatore:
    def __init__(self, embedding: Embedding, esempi: dict[str, list[str]] | None = None,
                 soglia: float = SOGLIA, margine: float = MARGINE):
        p = profile()
        esempi = esempi_di() if esempi is None else esempi
        self.embedding, self.soglia, self.margine = embedding, soglia, margine
        self.esempi = esempi
        # RADICE: le lettere che contano per dire che una parola c'è negli esempi (it: 5, «lentamente» e
        # «lento» no). AZIONI: i verbi che chiedono di fare qualcosa (seleziona, copia, apri...).
        self.radice, self.azioni = p.stem_length, p.action_verbs
        self.classi = [c for c, elenco in esempi.items() for _ in elenco]
        self.vettori = embedding([_pulisci(f) for elenco in esempi.values() for f in elenco])
        # Per ogni comando: le radici delle parole di contenuto dei suoi esempi, e le parole intere.
        self.radici = {c: {w[:self.radice] for f in elenco for w in contenuto(f)} for c, elenco in esempi.items()}
        self.parole = {c: {w for f in elenco for w in _parole(f)} for c, elenco in esempi.items()}

    def punteggi(self, testo: str, vettore=None) -> dict[str, float]:
        """Per ogni classe, la somiglianza con il suo esempio più vicino."""
        v = self.embedding([_pulisci(testo)])[0] if vettore is None else vettore
        sim = self.vettori @ v
        out: dict[str, float] = {}
        for c, s in zip(self.classi, sim):
            if s > out.get(c, -1.0):
                out[c] = float(s)
        return out

    def ammesso(self, testo: str, comando: str) -> bool:
        """Le parole della frase stanno tutte negli esempi del comando, e non c'è un'azione che non usa."""
        if any(w in self.azioni and w not in self.parole[comando] for w in _parole(testo)):
            return False
        return all(w[:self.radice] in self.radici[comando] for w in contenuto(testo))

    def decidi(self, punteggi: dict[str, float], testo: str) -> str | None:
        if not contenuto(testo):
            return None  # solo parole neutre: la somiglianza non basta a dire quale comando
        candidati = [c for c in punteggi if c != CERVELLO and self.ammesso(testo, c)]
        if not candidati:
            return None
        migliore = max(candidati, key=punteggi.get)
        s = punteggi[migliore]
        if s >= self.soglia and s - punteggi.get(CERVELLO, -1.0) >= self.margine:
            return migliore
        return None

    def __call__(self, testo: str) -> str | None:
        return self.decidi(self.punteggi(testo), testo)


# --- insieme ----------------------------------------------------------------------------------------

_classificatore: Classificatore | None = None


def prepara(attesa: bool = False) -> None:
    """Carica il classificatore in un thread a parte (nel processo dell'assistente)."""
    def carica() -> None:
        global _classificatore
        try:
            from .impostazioni import leggi

            if not leggi("intelligenti.classificatore"):
                log.info("Classificatore dei comandi detti: spento nelle impostazioni")
                return
            if not (CARTELLA / "onnx" / FILE_MODELLO).exists():
                log.info("Classificatore dei comandi detti: modello assente (%s), vale solo la grammatica", CARTELLA)
                return
            t0 = time.perf_counter()
            _classificatore = Classificatore(Embedding(), soglia=leggi("intelligenti.soglia_comandi"))
            log.info("Classificatore dei comandi detti pronto in %.1f s (%d esempi)", time.perf_counter() - t0,
                     len(_classificatore.classi))
        except Exception:
            log.exception("Classificatore dei comandi detti non disponibile: vale solo la grammatica")

    t = threading.Thread(target=carica, name="classificatore", daemon=True)
    t.start()
    if attesa:
        t.join()


def comando(testo: str) -> str | None:
    """Il comando del lettore se la frase lo è (grammatica, poi classificatore), se no None: va al cervello."""
    trovato = grammatica(testo)
    if trovato or _classificatore is None:
        return trovato
    t0 = time.perf_counter()
    p = _classificatore.punteggi(testo)
    trovato = _classificatore.decidi(p, testo)
    migliore = max((c for c in p if c != CERVELLO), key=p.get)
    log.info("Classificatore: «%s» -> %s (%s %.3f, cervello %.3f, %.0f ms)", testo[:80], trovato or CERVELLO,
             migliore, p[migliore], p.get(CERVELLO, 0), (time.perf_counter() - t0) * 1000)
    return trovato
