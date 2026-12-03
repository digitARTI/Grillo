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

import logging
import re
import threading
import time
from pathlib import Path

log = logging.getLogger("grillo.instrada")

# --- 1. grammatica fissa ------------------------------------------------------------------------

# frase intera (dopo la pulizia) -> metodo del lettore (lettore.COMANDI)
_FRASI = {
    "leggi il titolo|che finestra e|in che finestra sono|titolo della finestra": "leggi_titolo",
    "dove sono|dove mi trovo": "dove_sono",
    "che ore sono|che ora e|dimmi l ora|che giorno e oggi|che giorno e": "leggi_ora",
    "leggi la finestra|leggi tutta la finestra|leggi tutto": "leggi_finestra",
    "leggi da qui|continua a leggere|leggi da qui in poi": "leggi_da_qui",
    "leggi la selezione|cosa ho selezionato|che cosa ho selezionato": "leggi_selezione",
    "leggi la barra di stato|barra di stato": "leggi_stato",
    "leggi la riga|che riga e": "leggi_riga",
    "descrivi la schermata|descrivi lo schermo|cosa c e sullo schermo|che cosa c e sullo schermo": "descrivi_schermata",
    "riassumi|riassumi la pagina|riassumi la schermata|fammi un riassunto": "riassumi",
    "parla piu veloce|piu veloce|voce piu veloce": "piu_veloce",
    "parla piu lento|parla piu piano|piu lento|voce piu lenta": "piu_lento",
    # Non «alza il volume»: di solito si intende quello del PC, che è un compito dell'assistente.
    "parla piu forte|voce piu forte|alza la voce": "piu_forte",
    "voce piu bassa|abbassa la voce": "piu_piano",
    "ripeti|ripeti la risposta|cosa hai detto": "ripeti_risposta",
}
_PER_FRASE = {f: comando for frasi, comando in _FRASI.items() for f in frasi.split("|")}
_ACCENTI = str.maketrans("àáèéìíòóùú", "aaeeiioouu")
_RICHIAMI = re.compile(r"^(?:(?:ehi|ehm|allora|senti|scusa|ok|okay|grillo|per favore)\s+)+|"
                       r"(?:\s+(?:per favore|grazie|grillo))+$")


def _pulisci(testo: str) -> str:
    """Minuscole, niente punteggiatura, niente «Grillo», «per favore», «ehm» all'inizio o alla fine."""
    testo = re.sub(r"[^\w\s']", " ", testo.lower()).replace("'", " ")
    return _RICHIAMI.sub("", " ".join(testo.split())).strip()


def grammatica(testo: str) -> str | None:
    return _PER_FRASE.get(_pulisci(testo).translate(_ACCENTI))


# --- 2. classificatore locale ---------------------------------------------------------------------

CERVELLO = "cervello"
CARTELLA = Path(__file__).resolve().parent.parent / "modelli" / "classificatore" / "multilingual-e5-small"
FILE_MODELLO = "model_qint8_avx512_vnni.onnx"
SOGLIA = 0.85   # somiglianza minima con un esempio del comando
MARGINE = 0.0   # di quanto deve battere la richiesta per l'assistente più simile
RADICE = 5      # lettere che contano per dire che una parola c'è negli esempi («lentamente» e «lento» no)

# Parole che non dicono di che cosa si parla: articoli, domande, cortesia, «leggi» e «dimmi».
NEUTRE = frozenset("""il lo la i gli le l un uno una di a da in con su per tra fra del dello della dei degli delle al
allo alla ai agli alle dal dalla dai nel nello nella nei sul sullo sulla e o ma che chi cosa come dove quale quali
qual quanto quanta mi ti ci si me te ne sono sei ho hai ha c po pure adesso ora ancora gia bene poco favore grazie
puoi potresti sai saresti riesci dirmi dimmi dici vorrei voglio fammi fai questo questa questi queste quello quella
qui qua ehm allora ok okay grillo scusa senti ehi non piu molto tanto troppo tutto tutta leggi leggimi rileggi
leggere scritto dice dicono cos com""".split())
# Verbi che chiedono di fare qualcosa: una frase che li contiene è per l'assistente, a meno che il
# comando li usi nei suoi esempi («vai avanti a leggere»).
AZIONI = frozenset("""seleziona copia incolla apri chiudi scrivi manda invia cerca clicca premi salva stampa elimina
cancella crea metti imposta registra traduci compila cambia vai torna aggiorna installa spegni accendi attiva
disattiva blocca condividi inoltra rispondi scarica rinomina fissa ricordami rifai annulla""".split())

# Esempi per comando, detti come li direbbe una persona (Whisper scrive senza punteggiatura sicura).
# Le richieste per l'assistente sono tante e varie apposta: sono loro a tenere stretto il campo.
ESEMPI: dict[str, list[str]] = {
    "leggi_titolo": ["leggi il titolo", "che finestra è", "in che finestra sono", "titolo della finestra",
                     "come si chiama questa finestra", "dimmi il titolo", "che programma ho davanti",
                     "leggimi il titolo della finestra", "qual è la finestra aperta adesso"],
    "dove_sono": ["dove sono", "dove mi trovo", "dove sono adesso", "dimmi dove sono", "su cosa sono",
                  "dove ho il focus", "su che elemento sono", "in che punto sono"],
    "leggi_ora": ["che ore sono", "che ora è", "dimmi l'ora", "che giorno è oggi", "che giorno è",
                  "mi dici l'ora", "che data è oggi", "quanti ne abbiamo oggi", "dimmi la data di oggi"],
    "leggi_finestra": ["leggi la finestra", "leggi tutta la finestra", "leggi tutto",
                       "leggimi tutto quello che c'è nella finestra", "cosa c'è scritto nella finestra",
                       "leggi tutto il contenuto della finestra"],
    "leggi_da_qui": ["leggi da qui", "continua a leggere", "leggi da qui in poi", "vai avanti a leggere",
                     "leggi il resto", "prosegui la lettura", "leggi dal punto dove sono"],
    "leggi_selezione": ["leggi la selezione", "cosa ho selezionato", "che cosa ho selezionato",
                        "leggimi il testo selezionato", "cosa è evidenziato", "dimmi cosa ho selezionato"],
    "leggi_stato": ["leggi la barra di stato", "barra di stato", "cosa dice la barra di stato",
                    "leggimi la barra di stato in basso"],
    "leggi_riga": ["leggi la riga", "che riga è", "leggimi la riga corrente", "cosa c'è su questa riga",
                   "leggi la riga dove sono"],
    "descrivi_schermata": ["descrivi la schermata", "descrivi lo schermo", "cosa c'è sullo schermo",
                           "che cosa c'è sullo schermo", "com'è fatta questa finestra", "descrivimi cosa vedi",
                           "che cosa si vede sullo schermo"],
    "riassumi": ["riassumi", "riassumi la pagina", "riassumi la schermata", "fammi un riassunto",
                 "di cosa parla questa pagina", "in breve cosa dice questa pagina", "riassumimi il testo sullo schermo"],
    "piu_veloce": ["parla più veloce", "più veloce", "voce più veloce", "accelera la voce", "parla più in fretta"],
    "piu_lento": ["parla più lento", "più lento", "voce più lenta", "rallenta la voce", "parla più lentamente"],
    "piu_forte": ["parla più forte", "voce più forte", "alza la voce", "non ti sento bene, parla più forte"],
    "piu_piano": ["voce più bassa", "abbassa la voce", "parla a voce più bassa", "parla più sottovoce"],
    "ripeti_risposta": ["ripeti", "ripeti la risposta", "cosa hai detto", "puoi ripetere", "ridimmi la risposta",
                        "non ho capito, ripeti"],
    CERVELLO: [
        "apri il blocco note", "apri word", "apri google chrome", "chiudi excel", "chiudi questa finestra",
        "apri la finestra delle impostazioni", "apri la cartella documenti", "crea un nuovo documento",
        "salva il file", "stampa questo documento", "rinomina il file", "cerca il file preventivo",
        "dove ho salvato il file", "dove sono i miei file", "dove si trova milano", "dove si trova la stazione",
        "scrivi una mail a mario", "leggi la mail di mario", "leggi l'ultima mail", "leggimi le mail di oggi",
        "rispondi a mario che arrivo", "inoltra questa mail a giulia", "elimina la mail", "scarica l'allegato",
        "quante mail non lette ho", "riassumi la mail di paolo", "fammi un riassunto delle mail di oggi",
        "riassumi il documento e mandalo a paolo", "manda un messaggio su teams a paolo",
        "leggi l'ultimo messaggio di teams", "cosa ho in calendario oggi", "fissa una riunione domani alle dieci",
        "che tempo fa domani", "che ore sono a new york", "che giorno è pasqua quest'anno",
        "a che ora parte il treno per roma", "imposta un timer di cinque minuti", "ricordami di chiamare luca",
        "alza il volume", "abbassa il volume", "alza il volume della musica", "metti in pausa la musica",
        "abbassa la luminosità", "spegni il computer", "blocca il pc", "attiva il bluetooth",
        "copia questo testo", "incolla", "seleziona tutto", "copia la selezione", "scrivi ciao a tutti",
        "clicca su invia", "premi il pulsante salva", "vai alla pagina successiva", "torna indietro",
        "aggiorna la pagina", "cerca su internet le ricette di pasta", "traduci questa frase in inglese",
        "che cos'è la fotosintesi", "quanto fa ventiquattro per diciassette", "chi ha scritto i promessi sposi",
        "registra due ore su gestionale", "apri il ticket 4512", "leggi il ticket 4512",
        "compila il modulo con i miei dati", "metti in grassetto il titolo", "cambia il titolo del documento",
        "leggi tutto il documento di mario", "descrivi la foto che mi ha mandato giulia",
        "cosa c'è nel file preventivo", "scrivi nella barra di ricerca meteo", "cerca la riga con il totale",
        "rifai l'ultima operazione", "annulla", "raccontami una barzelletta", "come stai", "grazie mille",
        "va bene", "sì procedi", "no lascia stare", "ascolta", "mandami la schermata", "condividi lo schermo",
        "apri il pannello di controllo", "installa un programma", "chiudi tutte le finestre",
        "leggi la pagina di wikipedia sulla luna", "vai sul sito della banca", "apri youtube",
    ],
}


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
    """Le parole che dicono di che cosa si parla (non quelle di NEUTRE)."""
    return [w for w in _parole(testo) if w not in NEUTRE and len(w) > 1]


class Classificatore:
    def __init__(self, embedding: Embedding, esempi: dict[str, list[str]] = ESEMPI,
                 soglia: float = SOGLIA, margine: float = MARGINE):
        self.embedding, self.soglia, self.margine = embedding, soglia, margine
        self.esempi = esempi
        self.classi = [c for c, elenco in esempi.items() for _ in elenco]
        self.vettori = embedding([_pulisci(f) for elenco in esempi.values() for f in elenco])
        # Per ogni comando: le radici delle parole di contenuto dei suoi esempi, e le parole intere.
        self.radici = {c: {w[:RADICE] for f in elenco for w in contenuto(f)} for c, elenco in esempi.items()}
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
        if any(w in AZIONI and w not in self.parole[comando] for w in _parole(testo)):
            return False
        return all(w[:RADICE] in self.radici[comando] for w in contenuto(testo))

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
