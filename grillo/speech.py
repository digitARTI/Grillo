# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Voce veloce del lettore di schermo: parte subito e tace subito.

Kokoro (tts.py) è la voce delle risposte lunghe e ci mette più di un secondo a partire. Qui
serve l'opposto: una frase corta a ogni tasto, entro un decimo di secondo. I motori, scelti
con lettore.motore nelle impostazioni (LETTORE_MOTORE in sviluppo):

- piper (predefinito, scelta del proprietario del 18/11/2026): voce neurale in locale. Più
  naturale ma più lenta a sintetizzare: 30 ms una lettera, 100 ms «Invia, pulsante», 200-300 ms
  un focus con lo stato (tools/bench_voices.py). Per questo la frase si sintetizza a pezzi, virgola
  per virgola, e il primo pezzo suona mentre si preparano gli altri. Se il modello non c'è si
  ripiega sulla voce di Windows;
- onecore, sapi5, sapi5_altre: le voci di Windows (moderne, SAPI5 di Microsoft, SAPI5 di altri
  programmi; vedi voices.py), 6-56 ms a frase. Le più pronte. Ognuno ha la sua voce nelle impostazioni;
  se il motore non ha voci si usa OneCore.

In tutti e due i casi:

- la sintesi è fatta in memoria;
- il silenzio che la voce mette all'inizio di ogni frase (oltre 100 ms) si taglia;
- l'audio esce da un flusso sempre aperto e a bassa latenza: non si apre niente a ogni frase,
  e per tacere basta svuotare la coda.

Misurato su questo portatile: suonando con SAPI direttamente la prima parola arriva dopo circa
260 ms; così resta sotto i 100.

Con Grillo intero (fase 3 del piano) questa è l'unica voce: anche le risposte dell'assistente
passano da qui, su un canale a parte. La lettura ha la precedenza: mentre il lettore parla la
risposta aspetta, poi riprende; un tasto dell'utente (taci) zittisce tutte e due.
"""

import collections
import logging
import os
import queue
import re
import threading
import time
from typing import Callable

import numpy as np

from . import events  # noqa: F401  imposta COM multithread prima che si carichi pythoncom
from . import voices
from .settings import read
from .languages import is_voice_language

log = logging.getLogger("grillo.speech")

_VOICES = tuple(rf"{root}\{path}" for root, path in voices.CATEGORIES)  # le stesse dell'elenco delle impostazioni
_NON_XML = 16        # il testo si legge così com'è, anche se contiene < e >
_THRESHOLD = 250        # ampiezza sotto la quale è silenzio (campioni a 16 bit)
SPEED = (-10, 10)
VOLUME = (10, 100)  # col silenzio non si saprebbe come tornare
_LONG, _START = 7, 4  # un pezzo con più di 7 parole parte dalle prime 4
VOICE_WAITS = (2.0, 5.0, 10.0, 30.0)  # secondi tra un tentativo e l'altro quando la voce non parte
PREPARE_AFTER = 2.0      # secondi di silenzio dopo i quali la voce prepara una frase breve in anticipo
# Pezzi di frase sintetizzati con Piper tenuti in memoria: tornando su un elemento (Tab avanti e
# indietro in una finestra) il nome e il ruolo non si sintetizzano di nuovo. Solo pezzi corti: una
# riga di testo difficilmente si ripete, e ogni secondo di audio a 48 kHz pesa circa 100 kB.
_REMEMBER, _SHORT_CHUNK = 300, 40
_WORDS = re.compile(r"[^\s\\/]+[\\/]?|[\\/]")
_PIECES = re.compile(r"(?<=[,;:.!?])\s+")  # dove una frase si può spezzare senza che si senta



def _description(token) -> str:
    try:
        return token.GetDescription() if token is not None else "Windows default"
    except Exception:
        return "?"


def error_signal() -> None:
    """Tre toni bassi, che non passano dalla sintesi: la voce non parte e l'utente deve saperlo."""
    try:
        import winsound

        for _ in range(3):
            winsound.Beep(300, 250)
    except Exception:
        log.debug("Not even the beep is available", exc_info=True)


# Le tappe dal tasto al suono, in ordine. La loro somma è la misura intera (Voce.misure):
# - evento: dal tasto all'evento classico di Windows che sveglia il lettore;
# - lettore: dall'evento (o dal tasto) a quando il thread del lettore lo prende dalla sua coda;
# - descrizione: UI Automation e composizione della frase, fino alla richiesta alla voce;
# - coda voce: dalla richiesta a quando il thread della voce la prende;
# - sintesi: fino al primo pezzo di audio pronto;
# - consegna: fino a quando la scheda audio lo chiede (un giro del suo buffer);
# - uscita: la latenza che il flusso audio dichiara, fino alle casse.
STAGES = ("evento", "lettore", "descrizione", "coda voce", "sintesi", "consegna", "uscita")


def phases(since: float, stages: dict, now: float, output: float) -> dict[str, float | None]:
    """Il ritardo di una frase diviso in FASI, in millisecondi. None: quella tappa qui non c'è (l'eco
    di un tasto non aspetta nessun evento di Windows) e il suo tempo finisce nella fase dopo."""
    def ms(a, b):
        return (b - a) * 1000 if a is not None and b is not None else None

    signal, work = stages.get("segnale"), stages.get("lavoro")
    taken, ready = stages.get("presa"), stages.get("sintetizzata")
    return {
        "evento": ms(since, signal),
        "lettore": ms(signal if signal is not None else since, work),
        "descrizione": ms(work if work is not None else since, stages.get("richiesta")),
        "coda voce": ms(stages.get("richiesta"), taken),
        "sintesi": ms(taken, ready),
        "consegna": ms(ready, now),
        "uscita": output * 1000,
    }


class Speaker:
    """di() mette in coda una frase, taci() butta tutto. Si può chiamare da qualsiasi thread."""

    def __init__(self, mute: bool = False):
        # Per le prove: fa tutto tranne mandare l'audio alle casse (anche con GRILLO_MUTO=1 nell'ambiente,
        # per provare Grillo intero senza che parli).
        self.mute = mute or os.environ.get("GRILLO_MUTO") == "1"
        self.activate = True
        self.engine = ""  # «piper» o il motore di Windows usato: si sa quando la voce è pronta
        self._family = "onecore"  # il motore di Windows davvero usato (vedi _scegli)
        self.speed = read("lettore.velocita")  # dentro VELOCITA: i limiti sono nello schema
        self.volume = read("lettore.volume")
        self.pronunciation = None  # il dizionario di pronuncia (dizionario.Pronuncia), se c'è
        self.on_spoken = None   # (numero, «finito» o «interrotto») di un pezzo dell'assistente
        # (testo, millisecondi dalla richiesta al primo suono): per i log e per il banco di prova
        self.measures: collections.deque = collections.deque(maxlen=500)
        # Le stesse misure divise per fase (testo, {fase: millisecondi}), nello stesso ordine: vedi FASI
        self.phases: collections.deque = collections.deque(maxlen=500)
        # (quando il lettore ha cominciato il lavoro in corso, l'evento di Windows che l'ha svegliato o None):
        # lo dice il lettore con segna(), serve solo a dividere il ritardo in fasi
        self._stages: tuple[float, float | None] = (0.0, None)
        self.spoken: collections.deque = collections.deque(maxlen=500)  # le frasi, nell'ordine
        self.origin: float | None = None  # il tasto che ha chiesto la prossima frase, se si sa
        self._queue: queue.Queue = queue.Queue()
        self._gen = 0                     # cambia a ogni taci_lettura(): le frasi vecchie si scartano
        self._gen_ass = 0                 # lo stesso per le risposte dell'assistente
        self._lock = threading.Lock()
        self._audio = np.zeros(0, np.int16)
        # La risposta dell'assistente: [numero, audio] a pezzi, e [numero, None] alla fine di ognuna.
        self._ass: collections.deque = collections.deque()
        self._spoken_texts: queue.Queue = queue.Queue()
        self._wait: tuple[str, float, dict] | None = None  # frase in coda che non ha ancora suonato, e le sue tappe
        # Chi vuole sapere quando una frase comincia a suonare davvero (al_via di di): [campioni che mancano
        # prima del suo inizio, funzione]. La lettura continua ci tiene la barra braille al passo con la voce.
        self._marks: list[list] = []
        self._output = 0.0                # latenza dichiarata dal flusso audio, in secondi
        self._hz = 0                      # frequenza del flusso audio, quando la voce è pronta
        # Pezzi già sintetizzati con Piper, per (testo, velocità, respiro): le frasi preparate in anticipo
        # restano sempre, gli ultimi pezzi detti finché non ne arrivano _RICORDA più nuovi.
        self._cache: dict[tuple[str, int, bool], np.ndarray] = {}
        self._recent: collections.OrderedDict[tuple[str, int, bool], np.ndarray] = collections.OrderedDict()
        self._short_phrases: list[str] = []
        self._to_prepare: list[str] = []
        self._ready = threading.Event()
        threading.Thread(target=self._work_lock, name="voce-lettore", daemon=True).start()
        threading.Thread(target=self._announce_spoken, name="voce-detti", daemon=True).start()

    # --- da fuori ---------------------------------------------------------------------

    def say(self, text: str, interrupt: bool = True, since: float | None = None, force: bool = False,
           generation: int | None = None, raw: bool = False, written: bool = False,
           on_start: Callable[[], None] | None = None) -> None:
        """da: quando è nato il motivo per parlare (il tasto, l'evento), per misurare il ritardo vero.
        interrompi zittisce la lettura di prima, non la risposta dell'assistente: quella si ferma
        mentre il lettore parla e poi riprende (la zittisce solo taci, cioè un tasto dell'utente).
        forza: parla anche a voce spenta (Grillo più S), per le cose da cui dipende l'utente.
        generazione: quella letta da chi parla prima di cominciare (generazione()); se nel frattempo
        la lettura è stata zittita la frase non si dice. Serve a chi accoda più pezzi di fila.
        grezzo: senza dizionario di pronuncia (per far sentire una parola del dizionario stesso).
        scritto: è il testo di un campo o di un documento. Vale solo il dizionario dell'utente, senza
        le parole inglesi integrate: lì si deve sentire quello che c'è scritto.
        al_via: si chiama (dal thread dell'audio: deve solo mettere in coda) quando la frase comincia a
        suonare. Non si chiama se la frase non suona: voce spenta, zittita, sintesi fallita."""
        text = " ".join(str(text).split())
        if self.pronunciation and text and not raw:
            text = self.pronunciation(text, integrate=not written)
        if interrupt:
            self.silence_reading()
        since, self.origin = since or self.origin, None
        if text and (self.activate or force):
            now = time.perf_counter()
            since = since or now
            stages = {"richiesta": now}
            if on_start is not None:
                stages["al_via"] = on_start
            work, signal = self._stages
            if since <= work <= now:  # il lavoro del lettore che ha portato a questa frase, non uno di prima
                stages["lavoro"] = work
                if signal is not None and since <= signal <= work:
                    stages["segnale"] = signal
            self._queue.put((self._gen if generation is None else generation, text, since, None, stages))

    def mark(self, work: float, signal: float | None = None) -> None:
        """Il lettore comincia a occuparsi di qualcosa (lavoro) perché è arrivato un evento di Windows
        (segnale, None se è un tasto o una scadenza). Non cambia cosa si dice: serve a dividere il
        ritardo in fasi (vedi FASI e tools/bench_reader.py)."""
        self._stages = (work, signal)

    def say_assistant(self, text: str, n: int) -> None:
        """Una risposta dell'assistente detta con questa voce, sul canale dell'assistente."""
        text = " ".join(str(text).split())
        if self.pronunciation and text:
            text = self.pronunciation(text)
        if not text or not self.activate:
            self._spoken_texts.put((n, "finito"))
            return
        self._queue.put((self._gen_ass, text, time.perf_counter(), n, {}))

    def play_assistant(self, n: int, pcm: np.ndarray, hz: int) -> None:
        """Audio già pronto dell'assistente (Kokoro): si porta alla frequenza del flusso e va in coda."""
        if not self._ready.wait(15) or not self.activate or not len(pcm):
            self._spoken_texts.put((n, "finito"))
            return
        pcm = _resample(pcm.astype(np.int16), hz, self._hz)
        if self.volume < 100:
            pcm = (pcm.astype(np.int32) * self.volume // 100).astype(np.int16)
        with self._lock:
            self._ass.append([n, pcm])
            self._ass.append([n, None])

    def sound(self, name: str) -> None:
        """Un suono breve al posto di una parola: ascolto, penso, errore, fatto."""
        if not self._ready.wait(5) or not self.activate:
            return
        pcm = _sound(name, self._hz)
        if self.volume < 100:
            pcm = (pcm.astype(np.int32) * self.volume // 100).astype(np.int16)
        with self._lock:
            self._audio = np.concatenate((self._audio, pcm))

    def silence(self) -> None:
        """Un tasto dell'utente: zitti tutti, lettura e assistente."""
        self.silence_reading()
        self.silence_assistant()

    def silence_reading(self) -> None:
        with self._lock:
            self._gen += 1
            self._audio = np.zeros(0, np.int16)
            self._wait = None
            self._marks.clear()

    def silence_assistant(self) -> None:
        with self._lock:
            self._gen_ass += 1
            interrupted = list(dict.fromkeys(chunk[0] for chunk in self._ass))
            self._ass.clear()
        for n in interrupted:
            self._spoken_texts.put((n, "interrotto"))

    def assistant_speaks(self) -> bool:
        with self._lock:
            return bool(self._ass)

    def prepare(self, phrases: list[str]) -> None:
        """Frasi brevi (lettere, cifre, simboli) da sintetizzare in anticipo, quando la voce è libera:
        l'eco dei caratteri non aspetta più la sintesi."""
        self._short_phrases = list(dict.fromkeys(phrases))
        self._to_prepare = list(reversed(self._short_phrases))
        self._wake()

    def _wake(self) -> None:
        """Un elemento vuoto in coda: la voce, ferma ad aspettare, si accorge che c'è da preparare."""
        self._queue.put((None, "", 0.0, None, {}))

    def _announce_spoken(self) -> None:
        while True:
            n, outcome = self._spoken_texts.get()
            if self.on_spoken:
                try:
                    self.on_spoken(n, outcome)
                except Exception:
                    log.exception("Error in the end-of-answer notice")

    def speak(self) -> bool:
        # Conta anche la frase che si sta sintetizzando: con la voce neurale dura decimi di secondo,
        # e in quel momento la coda è vuota e l'audio non c'è ancora.
        with self._lock:
            return bool(len(self._audio)) or self._queue.unfinished_tasks > 0

    def generation(self) -> int:
        """Cambia ogni volta che la lettura viene zittita: quello che era in attesa non si dirà più."""
        return self._gen

    def play(self) -> bool:
        """C'è dell'audio che sta uscendo (parla dice anche se ne sta arrivando altro)."""
        with self._lock:
            return bool(len(self._audio))

    def wait_for(self, seconds: float = 10.0) -> None:
        """Fino alla fine di quello che sta dicendo (per le prove e per l'uscita)."""
        end = time.monotonic() + seconds
        while self.speak() and time.monotonic() < end:
            time.sleep(0.01)

    def change_speed(self, step: int) -> int:
        self.speed = max(SPEED[0], min(SPEED[1], self.speed + step))
        self._to_prepare = list(reversed(self._short_phrases))  # le frasi brevi, alla nuova velocità
        self._wake()
        return self.speed

    def change_volume(self, step: int) -> int:
        self.volume = max(VOLUME[0], min(VOLUME[1], self.volume + step))  # con i tasti non si arriva al silenzio
        return self.volume

    # --- thread della voce ------------------------------------------------------------

    def _work_lock(self) -> None:
        assert events.sys.coinit_flags == 0  # deve valere prima di caricare pythoncom
        import pythoncom
        import win32com.client

        # Multithread come tutto il processo del lettore (vedi eventi.py): un thread «apartment» che
        # aspetta su una coda blocca le iscrizioni agli eventi fatte dagli altri thread.
        pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)
        attempts = 0
        while True:
            stream = None
            try:
                voice = win32com.client.Dispatch("SAPI.SpVoice")
                stream, hz, data_format = self._open()
                # La prima sintesi carica la voce e costa 150 ms in più: meglio pagarli all'avvio. Serve anche a
                # sapere se la voce parla davvero: una SAPI5 rotta o solo a 32 bit si sceglie ma non parla, e il
                # lettore non deve restare muto. Si prova la candidata dopo.
                voice.AudioOutputStream = win32com.client.Dispatch("SAPI.SpMemoryStream")
                for n, (token, family) in enumerate(self._choose(win32com.client) or [(None, "onecore")]):
                    try:
                        if token is not None:
                            voice.Voice = token
                        voice.Speak("pronto", _NON_XML)
                    except Exception as e:
                        log.warning("The voice '%s' does not speak (%s): trying the next one", _description(token), e)
                        continue
                    if n:
                        log.warning("Using the voice '%s' instead of the chosen one", _description(token))
                    self._family = family
                    break
                else:
                    raise RuntimeError("No Windows voice speaks")
                break
            except Exception:
                # Nessuna voce parla: non si rinuncia. Il processo resta vivo (barra braille, comandi) e il
                # supervisore non lo riavvierebbe. Spesso è il servizio audio o la voce non ancora pronti
                # all'accesso.
                if stream is not None and hasattr(stream, "close"):
                    try:
                        stream.close()
                    except Exception:
                        log.debug("Audio stream not closed", exc_info=True)
                if attempts == 0:
                    log.exception("The reader voice does not start: trying again")
                    error_signal()
                    self._ready.set()  # chi aspetta la voce non resta fermo
                else:
                    log.warning("The reader voice still does not start (attempt %d)", attempts + 1)
                time.sleep(VOICE_WAITS[min(attempts, len(VOICE_WAITS) - 1)])
                attempts += 1
        if attempts:
            log.info("The reader voice started at attempt %d", attempts + 1)
            self.silence_reading()  # le frasi accumulate intanto sono vecchie
        piper = self._load_piper() if read("lettore.motore") == "piper" else None
        self.engine = "piper" if piper else self._family
        self._hz = hz
        log.info("Reader voice: %s, %d Hz, output %.0f ms", self._piper_name if piper else voice.Voice.GetDescription(),
                 hz, self._output * 1000)
        self._ready.set()

        done_one = False  # c'è una frase presa dalla coda e non ancora chiusa (vedi parla)

        def windows(text: str):
            mem = win32com.client.Dispatch("SAPI.SpMemoryStream")
            mem.Format.Type = data_format
            voice.AudioOutputStream = mem
            voice.Rate = self.speed
            voice.Speak(text, _NON_XML)
            yield _trim(np.frombuffer(bytes(mem.GetData()), dtype=np.int16), hz)

        while True:
            if done_one:
                self._queue.task_done()
                done_one = False
            try:
                # Con la voce ferma da un po' prepara le frasi brevi, una alla volta: mai mentre si sta
                # usando il lettore, dove ruberebbe il processore alla frase vera (misurato con 0,3 s di
                # attesa: un tasto arrivato durante una preparazione aspettava fino a 130 ms in più).
                gen, text, since, n, stages = self._queue.get(timeout=PREPARE_AFTER if piper and self._to_prepare else None)
            except queue.Empty:
                self._prepare_one(piper, hz)
                continue
            done_one = True
            stages["presa"] = time.perf_counter()
            on_start = stages.pop("al_via", None)
            assistant = n is not None
            if gen != (self._gen_ass if assistant else self._gen):
                if assistant:
                    self._spoken_texts.put((n, "interrotto"))
                continue  # nel frattempo è arrivato un tasto: non serve più
            first, finished = True, True
            try:
                for pcm in (self._synthesize_piper(piper, text, hz) if piper else windows(text)):
                    if self.volume < 100:
                        pcm = (pcm.astype(np.int32) * self.volume // 100).astype(np.int16)
                    with self._lock:
                        if gen != (self._gen_ass if assistant else self._gen):
                            finished = False
                            break  # un tasto mentre si sintetizzava: il resto della frase non serve
                        if assistant:
                            self._ass.append([n, pcm])
                            continue
                        if first and not len(self._audio) and self._wait is None:
                            stages["sintetizzata"] = time.perf_counter()
                            self._wait = (text, since, stages)
                        if first and on_start is not None:
                            self._marks.append([len(self._audio), on_start])  # parte dopo quello che c'è già
                        self._audio = np.concatenate((self._audio, pcm))
                        if first:
                            self.spoken.append(text)
                    first = False
            except Exception:
                log.exception("Speech synthesis failed for %r", text[:80])
            if assistant:
                with self._lock:
                    if finished and gen == self._gen_ass:
                        self._ass.append([n, None])
                        finished = None
                if finished is not None:
                    self._spoken_texts.put((n, "interrotto"))

    def _prepare_one(self, piper, hz: int) -> None:
        if not self._to_prepare:
            return
        text = self._to_prepare.pop()
        # Le frasi preparate a un'altra velocità non servono più: senza, ogni cambio di velocità ne
        # terrebbe in memoria un'altra serie.
        self._cache = {k: pcm for k, pcm in self._cache.items() if k[1] == self.speed}
        try:
            self._chunk(piper, text, self.speed, True, hz, fixed=True)
        except Exception as e:
            log.debug("Short phrase %r not prepared: %s", text, e)

    def _load_piper(self):
        """La voce neurale, se c'è il modello (lettore.voce_piper, altrimenti quello dell'assistente).
        Il lettore non scarica niente: deve partire anche senza rete."""
        from .config import CONFIG

        name = read("lettore.voce_piper") or CONFIG.piper_voice
        model = CONFIG.models_dir / "piper" / (name + ".onnx")
        try:
            if not model.exists():
                raise FileNotFoundError(model)
            from piper import PiperVoice, SynthesisConfig

            t0 = time.perf_counter()
            piper = self._piper_with_threads(PiperVoice, model, read("lettore.fili_piper"))
            self._piper_cfg, self._piper_name = SynthesisConfig, f"Piper {name}"
            list(piper.synthesize("pronto"))  # la prima sintesi costa di più: meglio pagarla all'avvio
            log.info("Piper %s loaded in %.1f s", name, time.perf_counter() - t0)
            return piper
        except Exception as e:
            log.warning("Neural voice not available (%s: %s): using the Windows voice", type(e).__name__, e)
            return None

    @staticmethod
    def _piper_with_threads(PiperVoice, model, threads: int):
        """Piper con pochi thread: con tutti i core si contende il processore con l'app che si sta
        leggendo, e una frase breve arriva più tardi (82 ms con 2, 117 con tutti). Il modello si carica
        una volta sola: mentre si carica tiene occupato Python, e il lettore aspetta."""
        if not threads:
            return PiperVoice.load(str(model))
        import inspect
        import json
        from pathlib import Path

        import onnxruntime
        from piper.config import PiperConfig

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads, options.inter_op_num_threads = threads, 1
        config = PiperConfig.from_dict(json.loads(Path(f"{model}.json").read_text(encoding="utf-8")))
        espeak = inspect.signature(PiperVoice.load).parameters["espeak_data_dir"].default
        return PiperVoice(config=config, session=onnxruntime.InferenceSession(
            str(model), sess_options=options, providers=["CPUExecutionProvider"]),
            espeak_data_dir=Path(espeak), download_dir=Path.cwd())

    def _synthesize_piper(self, piper, text: str, hz: int):
        """Un pezzo alla volta: il primo suona mentre si sintetizzano gli altri (Piper va a circa
        dieci volte il tempo reale, quindi tra un pezzo e l'altro non resta un buco)."""
        v = self.speed
        chunks = [p for p in _PIECES.split(text) if p.strip()]
        # Un inizio lungo senza virgole (un percorso, una frase intera) farebbe aspettare mezzo
        # secondo: partono da sole le prime parole. Si sente un piccolo stacco, ma il suono arriva
        # subito, ed è quello che conta mentre ci si sposta.
        attached = False
        # Le barre contano come spazi: un percorso è una parola sola lunghissima.
        if chunks and len(words := _WORDS.findall(chunks[0])) > _LONG:
            chunks[:1] = [" ".join(words[:_START]), " ".join(words[_START:])]
            attached = True
        for n, chunk in enumerate(chunks):
            pcm = self._chunk(piper, chunk, v, not (attached and n == 0), hz)
            if pcm is not None:
                yield pcm

    def _chunk(self, piper, chunk: str, v: int, breath: bool, hz: int, fixed: bool = False) -> np.ndarray | None:
        """Un pezzo di frase già alla frequenza del flusso: dalla memoria se c'è, altrimenti sintetizzato
        e ricordato. fisso: una frase preparata in anticipo, che non si dimentica. None: niente da dire.
        Solo dal thread della voce."""
        key = (chunk, v, breath)
        pcm = self._cache.get(key)
        if pcm is None:
            pcm = self._recent.pop(key, None)
            if pcm is not None:
                self._remember(key, pcm, fixed)  # torna tra i più recenti
        if pcm is not None:
            return pcm
        # La velocità del lettore (-10..10) diventa la durata dei suoni: 3 -> 0,77, 10 -> 0,5.
        cfg = self._piper_cfg(length_scale=1 / (1 + 0.1 * v) if v >= 0 else 1 - 0.1 * v)
        parts = list(piper.synthesize(chunk, syn_config=cfg))
        if not parts:
            return None
        since = parts[0].sample_rate
        pcm = _resample(_trim(np.concatenate([np.frombuffer(c.audio_int16_bytes, np.int16) for c in parts]),
                                  since, breath=breath), since, hz)
        if fixed or len(chunk) <= _SHORT_CHUNK:
            self._remember(key, pcm, fixed)
        return pcm

    def _remember(self, key: tuple[str, int, bool], pcm: np.ndarray, fixed: bool) -> None:
        if fixed:
            self._cache[key] = pcm
            return
        self._recent[key] = pcm
        while len(self._recent) > _REMEMBER:
            self._recent.popitem(last=False)  # il meno usato di recente

    def _choose(self, com) -> list:
        """Le voci da provare, in ordine, come (gettone SAPI, motore): la voce del motore scelto
        (lettore.voce_onecore, _sapi5 o _sapi5_altre: il nome, o un pezzo del nome), poi le italiane del
        motore, le italiane degli altri motori (prima OneCore), le altre. Un motore senza voci ripiega su
        OneCore. Con Piper sono le voci di riserva, se il modello non parte: quelle di OneCore."""
        try:
            from .settings import SETTINGS

            if (changed_ones := voices.migrate(SETTINGS, voices.listing())):
                log.info("Earlier voice choices moved to the new engines: %s", ", ".join(changed_ones))
        except Exception:
            log.exception("Cannot move the Windows voice chosen before")
        tokens: dict[str, list] = {f: [] for f in voices.FAMILIES}
        for n, category in enumerate(_VOICES):
            try:
                cat = com.Dispatch("SAPI.SpObjectTokenCategory")
                cat.SetId(category, False)
                for t in cat.EnumerateTokens():
                    try:
                        vendor = t.GetAttribute("Vendor")
                    except Exception:
                        vendor = ""
                    tokens[voices.family(n, vendor)].append(t)
            except Exception:
                continue
        engine = read("lettore.motore")
        family = engine if engine in voices.FAMILIES else "onecore"
        if not tokens[family]:
            log.warning("No voice for the engine %s: using Windows OneCore", family)
            family = "onecore" if tokens["onecore"] else next((f for f in tokens if tokens[f]), family)
        chosen_ones = tokens[family]
        before = []
        wanted = read(voices.FAMILIES[family])
        if wanted:
            try:
                found_one = voices.locate([t.GetDescription() for t in chosen_ones], wanted)
            except Exception:
                found_one = None
            if found_one is not None:
                before = [chosen_ones[found_one]]
            else:
                log.warning("The voice '%s' is not there: using the first voice of the language", wanted)

        def italian(t) -> bool:  # della lingua di Grillo (grillo/languages): italiana se è l'italiano
            try:
                return is_voice_language(t.GetAttribute("Language").lower().split(";")[0])
            except Exception:
                return False

        order = [family] + [f for f in voices.FAMILIES if f != family]
        groups = [(family, before)] + [(f, [t for t in tokens[f] if italian(t)]) for f in order] \
            + [(f, [t for t in tokens[f] if not italian(t)]) for f in order]
        candidates, seen_ones = [], set()
        for f, group in groups:
            for t in group:
                if (key := (f, _description(t))) not in seen_ones:
                    seen_ones.add(key)
                    candidates.append((t, f))
        if candidates and not before and not italian(candidates[0][0]):
            log.warning("No Windows voice for the language: using the first of the engine")
        return candidates

    def _open(self):
        """Il flusso audio: WASAPI a 48 kHz se c'è (pochi millisecondi), altrimenti quello predefinito."""
        if self.mute:
            return self._injected(22050), 22050, 22
        import sounddevice as sd

        from . import audio_devices

        tries = []
        # L'uscita scelta (vedi audio_devices.py): a 48 kHz, o alla sua frequenza se non ci va (WDM-KS).
        chosen = audio_devices.resolve(audio_devices.OUTPUT, read("audio.uscita"), read("audio.api_uscita"))
        if chosen is not None:
            tries.append((chosen, 48000, _SAPI_FORMATS[48000], 2))
            if (hz := audio_devices.device_rate(chosen)) in _SAPI_FORMATS and hz != 48000:
                tries.append((chosen, hz, _SAPI_FORMATS[hz], 2))
        for api in sd.query_hostapis():
            if "WASAPI" in api["name"] and api["default_output_device"] >= 0:
                tries.append((api["default_output_device"], 48000, 38, 2))  # 38 = 48 kHz, 16 bit, mono
        tries.append((None, 22050, 22, 1))                                   # 22 = 22 kHz, 16 bit, mono
        for device, hz, data_format, channels in tries:
            try:
                # WASAPI apre solo alla frequenza della periferica (una cuffia Bluetooth a 32 kHz non andava
                # a 48): con auto_convert la converte Windows.
                stream = sd.OutputStream(device=device, samplerate=hz, channels=channels, dtype="int16",
                                         latency="low", callback=self._play,
                                         extra_settings=audio_devices.extra_settings(device))
                stream.start()
                self._output = float(stream.latency)
                return stream, hz, data_format
            except Exception as e:
                log.info("Audio output %s at %d Hz not available (%s)", device, hz, e)
        log.warning("No audio output: the reader stays silent")
        error_signal()
        return self._injected(22050), 22050, 22

    def _injected(self, hz: int):
        """Senza casse (o in prova): l'audio si consuma lo stesso al ritmo vero, così «sta parlando»
        e i tempi hanno lo stesso significato."""
        def consume() -> None:
            out = np.zeros((hz // 100, 1), np.int16)
            while True:
                self._play(out, len(out))
                time.sleep(0.01)

        threading.Thread(target=consume, name="voce-muta", daemon=True).start()
        return None

    def _play(self, out, frames, *_):
        """Chiamata dalla scheda audio ogni pochi millisecondi: consegna i prossimi campioni. Prima la
        lettura; la risposta dell'assistente solo quando la lettura tace."""
        ended_up, started_ones = [], []
        with self._lock:
            wait = None
            if len(self._audio):
                chunk, self._audio = self._audio[:frames], self._audio[frames:]
                wait, self._wait = self._wait, None
                for mark_one in self._marks:
                    if mark_one[0] < len(chunk):
                        started_ones.append(mark_one[1])
                    mark_one[0] -= len(chunk)
                if started_ones:
                    self._marks = [s for s in self._marks if s[0] >= 0]
            else:
                parts, missing = [], frames
                while self._ass and (missing or self._ass[0][1] is None):
                    n, pcm = self._ass[0]
                    if pcm is None:
                        self._ass.popleft()
                        ended_up.append(n)
                        continue
                    parts.append(pcm[:missing])
                    if len(pcm) > missing:
                        self._ass[0][1] = pcm[missing:]
                        missing = 0
                    else:
                        missing -= len(pcm)
                        self._ass.popleft()
                chunk = np.concatenate(parts) if parts else self._audio[:0]
        for n in ended_up:
            self._spoken_texts.put((n, "finito"))
        for f in started_ones:
            try:
                f()
            except Exception:
                log.exception("al_via failed")
        if wait:
            now = time.perf_counter()
            self.measures.append((wait[0], (now - wait[1] + self._output) * 1000))
            self.phases.append((wait[0], phases(wait[1], wait[2], now, self._output)))
        out[:len(chunk)] = chunk[:, None]
        out[len(chunk):] = 0


# Le frequenze che SAPI sa scrivere, con il loro formato (SPSTREAMFORMAT: 16 bit, mono).
_SAPI_FORMATS = {16000: 18, 22050: 22, 24000: 26, 32000: 30, 44100: 34, 48000: 38}


def _resample(pcm: np.ndarray, since: int, a: int) -> np.ndarray:
    """Porta l'audio alla frequenza del flusso (Piper esce a 22 kHz, le casse vanno a 48). Nel
    dominio delle frequenze: non aggiunge il fruscio di un'interpolazione semplice, e su un pezzo
    di frase costa pochi millisecondi."""
    if since == a or not len(pcm):
        return pcm
    # Lunghezze comode per la trasformata (un blocco base per una potenza di due), con del silenzio
    # in coda: con una lunghezza qualsiasi lo stesso calcolo costa dieci volte tanto.
    common = int(np.gcd(since, a))
    base, k = since // common, 1
    while base * k < len(pcm):
        k *= 2
    inside, outside = base * k, a // common * k
    spectrum = np.fft.rfft(pcm.astype(np.float32), inside)
    new = np.zeros(outside // 2 + 1, dtype=spectrum.dtype)
    m = min(len(spectrum), len(new))
    new[:m] = spectrum[:m]
    wave = np.fft.irfft(new, outside)[:int(round(len(pcm) * a / since))] * (outside / inside)
    return np.clip(wave, -32768, 32767).astype(np.int16)


_SOUNDS = {  # (frequenza, millisecondi) uno dopo l'altro
    "ascolto": ((660, 60), (880, 70)),
    "penso": ((523, 70),),
    "errore": ((440, 110), (330, 160)),
    "fatto": ((880, 60),),
    "rotore": ((784, 50), (988, 60)),   # entrata nella modalità touchpad
}


def _sound(name: str, hz: int) -> np.ndarray:
    """Toni brevi e morbidi, generati qui: niente file da distribuire."""
    parts = []
    for f, ms in _SOUNDS.get(name, ((660, 60),)):
        t = np.arange(int(hz * ms / 1000)) / hz
        wave = np.sin(2 * np.pi * f * t) * 0.22 * 32767
        edge = min(len(t) // 4, int(hz * 0.008))
        if edge:
            ramp = np.linspace(0, 1, edge)
            wave[:edge] *= ramp
            wave[-edge:] *= ramp[::-1]
        parts += [wave, np.zeros(int(hz * 0.015))]
    return np.concatenate(parts).astype(np.int16)


def _trim(pcm: np.ndarray, hz: int, breath: bool = True) -> np.ndarray:
    """Toglie il silenzio all'inizio (ritardo puro) e accorcia quello alla fine. Senza respiro:
    per un pezzo tagliato a metà frase, che deve attaccarsi al seguente."""
    strong = np.flatnonzero(np.abs(pcm) > _THRESHOLD)
    if not len(strong):
        return pcm[:0]
    begin = max(0, strong[0] - hz // 200)          # 5 ms prima del primo suono
    end = min(len(pcm), strong[-1] + (hz // 12 if breath else hz // 50))  # un respiro tra una frase e l'altra
    return pcm[begin:end]
