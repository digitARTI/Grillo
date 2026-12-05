# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Voce veloce del lettore di schermo: parte subito e tace subito.

Kokoro (tts.py) è la voce delle risposte lunghe e ci mette più di un secondo a partire. Qui
serve l'opposto: una frase corta a ogni tasto, entro un decimo di secondo. I motori, scelti
con lettore.motore nelle impostazioni (LETTORE_MOTORE in sviluppo):

- piper (predefinito, scelta del proprietario del 18/11/2026): voce neurale in locale. Più
  naturale ma più lenta a sintetizzare: 30 ms una lettera, 100 ms «Invia, pulsante», 200-300 ms
  un focus con lo stato (tools/bench_voci.py). Per questo la frase si sintetizza a pezzi, virgola
  per virgola, e il primo pezzo suona mentre si preparano gli altri. Se il modello non c'è si
  ripiega sulla voce di Windows;
- onecore, sapi5, sapi5_altre: le voci di Windows (moderne, SAPI5 di Microsoft, SAPI5 di altri
  programmi; vedi voci.py), 6-56 ms a frase. Le più pronte. Ognuno ha la sua voce nelle impostazioni;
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

from . import eventi  # noqa: F401  imposta COM multithread prima che si carichi pythoncom
from . import voci
from .impostazioni import leggi
from .languages import is_voice_language

log = logging.getLogger("grillo.parlato")

_VOCI = tuple(rf"{radice}\{percorso}" for radice, percorso in voci.CATEGORIE)  # le stesse dell'elenco delle impostazioni
_NON_XML = 16        # il testo si legge così com'è, anche se contiene < e >
_SOGLIA = 250        # ampiezza sotto la quale è silenzio (campioni a 16 bit)
VELOCITA = (-10, 10)
VOLUME = (10, 100)  # col silenzio non si saprebbe come tornare
_LUNGO, _INIZIO = 7, 4  # un pezzo con più di 7 parole parte dalle prime 4
ATTESE_VOCE = (2.0, 5.0, 10.0, 30.0)  # secondi tra un tentativo e l'altro quando la voce non parte
PREPARA_DOPO = 2.0      # secondi di silenzio dopo i quali la voce prepara una frase breve in anticipo
# Pezzi di frase sintetizzati con Piper tenuti in memoria: tornando su un elemento (Tab avanti e
# indietro in una finestra) il nome e il ruolo non si sintetizzano di nuovo. Solo pezzi corti: una
# riga di testo difficilmente si ripete, e ogni secondo di audio a 48 kHz pesa circa 100 kB.
_RICORDA, _PEZZO_CORTO = 300, 40
_PAROLE = re.compile(r"[^\s\\/]+[\\/]?|[\\/]")
_PEZZI = re.compile(r"(?<=[,;:.!?])\s+")  # dove una frase si può spezzare senza che si senta



def _descrizione(gettone) -> str:
    try:
        return gettone.GetDescription() if gettone is not None else "Windows default"
    except Exception:
        return "?"


def segnale_errore() -> None:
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
FASI = ("evento", "lettore", "descrizione", "coda voce", "sintesi", "consegna", "uscita")


def fasi(da: float, tappe: dict, adesso: float, uscita: float) -> dict[str, float | None]:
    """Il ritardo di una frase diviso in FASI, in millisecondi. None: quella tappa qui non c'è (l'eco
    di un tasto non aspetta nessun evento di Windows) e il suo tempo finisce nella fase dopo."""
    def ms(a, b):
        return (b - a) * 1000 if a is not None and b is not None else None

    segnale, lavoro = tappe.get("segnale"), tappe.get("lavoro")
    presa, pronta = tappe.get("presa"), tappe.get("sintetizzata")
    return {
        "evento": ms(da, segnale),
        "lettore": ms(segnale if segnale is not None else da, lavoro),
        "descrizione": ms(lavoro if lavoro is not None else da, tappe.get("richiesta")),
        "coda voce": ms(tappe.get("richiesta"), presa),
        "sintesi": ms(presa, pronta),
        "consegna": ms(pronta, adesso),
        "uscita": uscita * 1000,
    }


class Voce:
    """di() mette in coda una frase, taci() butta tutto. Si può chiamare da qualsiasi thread."""

    def __init__(self, muta: bool = False):
        # Per le prove: fa tutto tranne mandare l'audio alle casse (anche con GRILLO_MUTO=1 nell'ambiente,
        # per provare Grillo intero senza che parli).
        self.muta = muta or os.environ.get("GRILLO_MUTO") == "1"
        self.attiva = True
        self.motore = ""  # «piper» o il motore di Windows usato: si sa quando la voce è pronta
        self._famiglia = "onecore"  # il motore di Windows davvero usato (vedi _scegli)
        self.velocita = leggi("lettore.velocita")  # dentro VELOCITA: i limiti sono nello schema
        self.volume = leggi("lettore.volume")
        self.pronuncia = None  # il dizionario di pronuncia (dizionario.Pronuncia), se c'è
        self.su_detto = None   # (numero, «finito» o «interrotto») di un pezzo dell'assistente
        # (testo, millisecondi dalla richiesta al primo suono): per i log e per il banco di prova
        self.misure: collections.deque = collections.deque(maxlen=500)
        # Le stesse misure divise per fase (testo, {fase: millisecondi}), nello stesso ordine: vedi FASI
        self.fasi: collections.deque = collections.deque(maxlen=500)
        # (quando il lettore ha cominciato il lavoro in corso, l'evento di Windows che l'ha svegliato o None):
        # lo dice il lettore con segna(), serve solo a dividere il ritardo in fasi
        self._tappe: tuple[float, float | None] = (0.0, None)
        self.detto: collections.deque = collections.deque(maxlen=500)  # le frasi, nell'ordine
        self.origine: float | None = None  # il tasto che ha chiesto la prossima frase, se si sa
        self._coda: queue.Queue = queue.Queue()
        self._gen = 0                     # cambia a ogni taci_lettura(): le frasi vecchie si scartano
        self._gen_ass = 0                 # lo stesso per le risposte dell'assistente
        self._lock = threading.Lock()
        self._audio = np.zeros(0, np.int16)
        # La risposta dell'assistente: [numero, audio] a pezzi, e [numero, None] alla fine di ognuna.
        self._ass: collections.deque = collections.deque()
        self._detti: queue.Queue = queue.Queue()
        self._attesa: tuple[str, float, dict] | None = None  # frase in coda che non ha ancora suonato, e le sue tappe
        # Chi vuole sapere quando una frase comincia a suonare davvero (al_via di di): [campioni che mancano
        # prima del suo inizio, funzione]. La lettura continua ci tiene la barra braille al passo con la voce.
        self._segni: list[list] = []
        self._uscita = 0.0                # latenza dichiarata dal flusso audio, in secondi
        self._hz = 0                      # frequenza del flusso audio, quando la voce è pronta
        # Pezzi già sintetizzati con Piper, per (testo, velocità, respiro): le frasi preparate in anticipo
        # restano sempre, gli ultimi pezzi detti finché non ne arrivano _RICORDA più nuovi.
        self._cache: dict[tuple[str, int, bool], np.ndarray] = {}
        self._recenti: collections.OrderedDict[tuple[str, int, bool], np.ndarray] = collections.OrderedDict()
        self._frasi_corte: list[str] = []
        self._da_preparare: list[str] = []
        self._pronta = threading.Event()
        threading.Thread(target=self._lavora, name="voce-lettore", daemon=True).start()
        threading.Thread(target=self._annuncia_detti, name="voce-detti", daemon=True).start()

    # --- da fuori ---------------------------------------------------------------------

    def di(self, testo: str, interrompi: bool = True, da: float | None = None, forza: bool = False,
           generazione: int | None = None, grezzo: bool = False, scritto: bool = False,
           al_via: Callable[[], None] | None = None) -> None:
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
        testo = " ".join(str(testo).split())
        if self.pronuncia and testo and not grezzo:
            testo = self.pronuncia(testo, integrate=not scritto)
        if interrompi:
            self.taci_lettura()
        da, self.origine = da or self.origine, None
        if testo and (self.attiva or forza):
            adesso = time.perf_counter()
            da = da or adesso
            tappe = {"richiesta": adesso}
            if al_via is not None:
                tappe["al_via"] = al_via
            lavoro, segnale = self._tappe
            if da <= lavoro <= adesso:  # il lavoro del lettore che ha portato a questa frase, non uno di prima
                tappe["lavoro"] = lavoro
                if segnale is not None and da <= segnale <= lavoro:
                    tappe["segnale"] = segnale
            self._coda.put((self._gen if generazione is None else generazione, testo, da, None, tappe))

    def segna(self, lavoro: float, segnale: float | None = None) -> None:
        """Il lettore comincia a occuparsi di qualcosa (lavoro) perché è arrivato un evento di Windows
        (segnale, None se è un tasto o una scadenza). Non cambia cosa si dice: serve a dividere il
        ritardo in fasi (vedi FASI e tools/bench_lettore.py)."""
        self._tappe = (lavoro, segnale)

    def di_assistente(self, testo: str, n: int) -> None:
        """Una risposta dell'assistente detta con questa voce, sul canale dell'assistente."""
        testo = " ".join(str(testo).split())
        if self.pronuncia and testo:
            testo = self.pronuncia(testo)
        if not testo or not self.attiva:
            self._detti.put((n, "finito"))
            return
        self._coda.put((self._gen_ass, testo, time.perf_counter(), n, {}))

    def suona_assistente(self, n: int, pcm: np.ndarray, hz: int) -> None:
        """Audio già pronto dell'assistente (Kokoro): si porta alla frequenza del flusso e va in coda."""
        if not self._pronta.wait(15) or not self.attiva or not len(pcm):
            self._detti.put((n, "finito"))
            return
        pcm = _ricampiona(pcm.astype(np.int16), hz, self._hz)
        if self.volume < 100:
            pcm = (pcm.astype(np.int32) * self.volume // 100).astype(np.int16)
        with self._lock:
            self._ass.append([n, pcm])
            self._ass.append([n, None])

    def suono(self, nome: str) -> None:
        """Un suono breve al posto di una parola: ascolto, penso, errore, fatto."""
        if not self._pronta.wait(5) or not self.attiva:
            return
        pcm = _suono(nome, self._hz)
        if self.volume < 100:
            pcm = (pcm.astype(np.int32) * self.volume // 100).astype(np.int16)
        with self._lock:
            self._audio = np.concatenate((self._audio, pcm))

    def taci(self) -> None:
        """Un tasto dell'utente: zitti tutti, lettura e assistente."""
        self.taci_lettura()
        self.taci_assistente()

    def taci_lettura(self) -> None:
        with self._lock:
            self._gen += 1
            self._audio = np.zeros(0, np.int16)
            self._attesa = None
            self._segni.clear()

    def taci_assistente(self) -> None:
        with self._lock:
            self._gen_ass += 1
            interrotti = list(dict.fromkeys(pezzo[0] for pezzo in self._ass))
            self._ass.clear()
        for n in interrotti:
            self._detti.put((n, "interrotto"))

    def assistente_parla(self) -> bool:
        with self._lock:
            return bool(self._ass)

    def prepara(self, frasi: list[str]) -> None:
        """Frasi brevi (lettere, cifre, simboli) da sintetizzare in anticipo, quando la voce è libera:
        l'eco dei caratteri non aspetta più la sintesi."""
        self._frasi_corte = list(dict.fromkeys(frasi))
        self._da_preparare = list(reversed(self._frasi_corte))
        self._sveglia()

    def _sveglia(self) -> None:
        """Un elemento vuoto in coda: la voce, ferma ad aspettare, si accorge che c'è da preparare."""
        self._coda.put((None, "", 0.0, None, {}))

    def _annuncia_detti(self) -> None:
        while True:
            n, esito = self._detti.get()
            if self.su_detto:
                try:
                    self.su_detto(n, esito)
                except Exception:
                    log.exception("Error in the end-of-answer notice")

    def parla(self) -> bool:
        # Conta anche la frase che si sta sintetizzando: con la voce neurale dura decimi di secondo,
        # e in quel momento la coda è vuota e l'audio non c'è ancora.
        with self._lock:
            return bool(len(self._audio)) or self._coda.unfinished_tasks > 0

    def generazione(self) -> int:
        """Cambia ogni volta che la lettura viene zittita: quello che era in attesa non si dirà più."""
        return self._gen

    def suona(self) -> bool:
        """C'è dell'audio che sta uscendo (parla dice anche se ne sta arrivando altro)."""
        with self._lock:
            return bool(len(self._audio))

    def aspetta(self, secondi: float = 10.0) -> None:
        """Fino alla fine di quello che sta dicendo (per le prove e per l'uscita)."""
        fine = time.monotonic() + secondi
        while self.parla() and time.monotonic() < fine:
            time.sleep(0.01)

    def cambia_velocita(self, passo: int) -> int:
        self.velocita = max(VELOCITA[0], min(VELOCITA[1], self.velocita + passo))
        self._da_preparare = list(reversed(self._frasi_corte))  # le frasi brevi, alla nuova velocità
        self._sveglia()
        return self.velocita

    def cambia_volume(self, passo: int) -> int:
        self.volume = max(VOLUME[0], min(VOLUME[1], self.volume + passo))  # con i tasti non si arriva al silenzio
        return self.volume

    # --- thread della voce ------------------------------------------------------------

    def _lavora(self) -> None:
        assert eventi.sys.coinit_flags == 0  # deve valere prima di caricare pythoncom
        import pythoncom
        import win32com.client

        # Multithread come tutto il processo del lettore (vedi eventi.py): un thread «apartment» che
        # aspetta su una coda blocca le iscrizioni agli eventi fatte dagli altri thread.
        pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)
        tentativi = 0
        while True:
            flusso = None
            try:
                voce = win32com.client.Dispatch("SAPI.SpVoice")
                flusso, hz, formato = self._apri()
                # La prima sintesi carica la voce e costa 150 ms in più: meglio pagarli all'avvio. Serve anche a
                # sapere se la voce parla davvero: una SAPI5 rotta o solo a 32 bit si sceglie ma non parla, e il
                # lettore non deve restare muto. Si prova la candidata dopo.
                voce.AudioOutputStream = win32com.client.Dispatch("SAPI.SpMemoryStream")
                for n, (gettone, famiglia) in enumerate(self._scegli(win32com.client) or [(None, "onecore")]):
                    try:
                        if gettone is not None:
                            voce.Voice = gettone
                        voce.Speak("pronto", _NON_XML)
                    except Exception as e:
                        log.warning("The voice '%s' does not speak (%s): trying the next one", _descrizione(gettone), e)
                        continue
                    if n:
                        log.warning("Using the voice '%s' instead of the chosen one", _descrizione(gettone))
                    self._famiglia = famiglia
                    break
                else:
                    raise RuntimeError("No Windows voice speaks")
                break
            except Exception:
                # Nessuna voce parla: non si rinuncia. Il processo resta vivo (barra braille, comandi) e il
                # supervisore non lo riavvierebbe. Spesso è il servizio audio o la voce non ancora pronti
                # all'accesso.
                if flusso is not None and hasattr(flusso, "close"):
                    try:
                        flusso.close()
                    except Exception:
                        log.debug("Audio stream not closed", exc_info=True)
                if tentativi == 0:
                    log.exception("The reader voice does not start: trying again")
                    segnale_errore()
                    self._pronta.set()  # chi aspetta la voce non resta fermo
                else:
                    log.warning("The reader voice still does not start (attempt %d)", tentativi + 1)
                time.sleep(ATTESE_VOCE[min(tentativi, len(ATTESE_VOCE) - 1)])
                tentativi += 1
        if tentativi:
            log.info("The reader voice started at attempt %d", tentativi + 1)
            self.taci_lettura()  # le frasi accumulate intanto sono vecchie
        piper = self._carica_piper() if leggi("lettore.motore") == "piper" else None
        self.motore = "piper" if piper else self._famiglia
        self._hz = hz
        log.info("Reader voice: %s, %d Hz, output %.0f ms", self._piper_nome if piper else voce.Voice.GetDescription(),
                 hz, self._uscita * 1000)
        self._pronta.set()

        fatta = False  # c'è una frase presa dalla coda e non ancora chiusa (vedi parla)

        def windows(testo: str):
            mem = win32com.client.Dispatch("SAPI.SpMemoryStream")
            mem.Format.Type = formato
            voce.AudioOutputStream = mem
            voce.Rate = self.velocita
            voce.Speak(testo, _NON_XML)
            yield _rifila(np.frombuffer(bytes(mem.GetData()), dtype=np.int16), hz)

        while True:
            if fatta:
                self._coda.task_done()
                fatta = False
            try:
                # Con la voce ferma da un po' prepara le frasi brevi, una alla volta: mai mentre si sta
                # usando il lettore, dove ruberebbe il processore alla frase vera (misurato con 0,3 s di
                # attesa: un tasto arrivato durante una preparazione aspettava fino a 130 ms in più).
                gen, testo, da, n, tappe = self._coda.get(timeout=PREPARA_DOPO if piper and self._da_preparare else None)
            except queue.Empty:
                self._prepara_una(piper, hz)
                continue
            fatta = True
            tappe["presa"] = time.perf_counter()
            al_via = tappe.pop("al_via", None)
            assistente = n is not None
            if gen != (self._gen_ass if assistente else self._gen):
                if assistente:
                    self._detti.put((n, "interrotto"))
                continue  # nel frattempo è arrivato un tasto: non serve più
            primo, finita = True, True
            try:
                for pcm in (self._sintesi_piper(piper, testo, hz) if piper else windows(testo)):
                    if self.volume < 100:
                        pcm = (pcm.astype(np.int32) * self.volume // 100).astype(np.int16)
                    with self._lock:
                        if gen != (self._gen_ass if assistente else self._gen):
                            finita = False
                            break  # un tasto mentre si sintetizzava: il resto della frase non serve
                        if assistente:
                            self._ass.append([n, pcm])
                            continue
                        if primo and not len(self._audio) and self._attesa is None:
                            tappe["sintetizzata"] = time.perf_counter()
                            self._attesa = (testo, da, tappe)
                        if primo and al_via is not None:
                            self._segni.append([len(self._audio), al_via])  # parte dopo quello che c'è già
                        self._audio = np.concatenate((self._audio, pcm))
                        if primo:
                            self.detto.append(testo)
                    primo = False
            except Exception:
                log.exception("Speech synthesis failed for %r", testo[:80])
            if assistente:
                with self._lock:
                    if finita and gen == self._gen_ass:
                        self._ass.append([n, None])
                        finita = None
                if finita is not None:
                    self._detti.put((n, "interrotto"))

    def _prepara_una(self, piper, hz: int) -> None:
        if not self._da_preparare:
            return
        testo = self._da_preparare.pop()
        # Le frasi preparate a un'altra velocità non servono più: senza, ogni cambio di velocità ne
        # terrebbe in memoria un'altra serie.
        self._cache = {k: pcm for k, pcm in self._cache.items() if k[1] == self.velocita}
        try:
            self._pezzo(piper, testo, self.velocita, True, hz, fisso=True)
        except Exception as e:
            log.debug("Short phrase %r not prepared: %s", testo, e)

    def _carica_piper(self):
        """La voce neurale, se c'è il modello (lettore.voce_piper, altrimenti quello dell'assistente).
        Il lettore non scarica niente: deve partire anche senza rete."""
        from .config import CONFIG

        nome = leggi("lettore.voce_piper") or CONFIG.piper_voice
        modello = CONFIG.models_dir / "piper" / (nome + ".onnx")
        try:
            if not modello.exists():
                raise FileNotFoundError(modello)
            from piper import PiperVoice, SynthesisConfig

            t0 = time.perf_counter()
            piper = self._piper_con_fili(PiperVoice, modello, leggi("lettore.fili_piper"))
            self._piper_cfg, self._piper_nome = SynthesisConfig, f"Piper {nome}"
            list(piper.synthesize("pronto"))  # la prima sintesi costa di più: meglio pagarla all'avvio
            log.info("Piper %s loaded in %.1f s", nome, time.perf_counter() - t0)
            return piper
        except Exception as e:
            log.warning("Neural voice not available (%s: %s): using the Windows voice", type(e).__name__, e)
            return None

    @staticmethod
    def _piper_con_fili(PiperVoice, modello, fili: int):
        """Piper con pochi thread: con tutti i core si contende il processore con l'app che si sta
        leggendo, e una frase breve arriva più tardi (82 ms con 2, 117 con tutti). Il modello si carica
        una volta sola: mentre si carica tiene occupato Python, e il lettore aspetta."""
        if not fili:
            return PiperVoice.load(str(modello))
        import inspect
        import json
        from pathlib import Path

        import onnxruntime
        from piper.config import PiperConfig

        opzioni = onnxruntime.SessionOptions()
        opzioni.intra_op_num_threads, opzioni.inter_op_num_threads = fili, 1
        config = PiperConfig.from_dict(json.loads(Path(f"{modello}.json").read_text(encoding="utf-8")))
        espeak = inspect.signature(PiperVoice.load).parameters["espeak_data_dir"].default
        return PiperVoice(config=config, session=onnxruntime.InferenceSession(
            str(modello), sess_options=opzioni, providers=["CPUExecutionProvider"]),
            espeak_data_dir=Path(espeak), download_dir=Path.cwd())

    def _sintesi_piper(self, piper, testo: str, hz: int):
        """Un pezzo alla volta: il primo suona mentre si sintetizzano gli altri (Piper va a circa
        dieci volte il tempo reale, quindi tra un pezzo e l'altro non resta un buco)."""
        v = self.velocita
        pezzi = [p for p in _PEZZI.split(testo) if p.strip()]
        # Un inizio lungo senza virgole (un percorso, una frase intera) farebbe aspettare mezzo
        # secondo: partono da sole le prime parole. Si sente un piccolo stacco, ma il suono arriva
        # subito, ed è quello che conta mentre ci si sposta.
        attaccato = False
        # Le barre contano come spazi: un percorso è una parola sola lunghissima.
        if pezzi and len(parole := _PAROLE.findall(pezzi[0])) > _LUNGO:
            pezzi[:1] = [" ".join(parole[:_INIZIO]), " ".join(parole[_INIZIO:])]
            attaccato = True
        for n, pezzo in enumerate(pezzi):
            pcm = self._pezzo(piper, pezzo, v, not (attaccato and n == 0), hz)
            if pcm is not None:
                yield pcm

    def _pezzo(self, piper, pezzo: str, v: int, respiro: bool, hz: int, fisso: bool = False) -> np.ndarray | None:
        """Un pezzo di frase già alla frequenza del flusso: dalla memoria se c'è, altrimenti sintetizzato
        e ricordato. fisso: una frase preparata in anticipo, che non si dimentica. None: niente da dire.
        Solo dal thread della voce."""
        chiave = (pezzo, v, respiro)
        pcm = self._cache.get(chiave)
        if pcm is None:
            pcm = self._recenti.pop(chiave, None)
            if pcm is not None:
                self._ricorda(chiave, pcm, fisso)  # torna tra i più recenti
        if pcm is not None:
            return pcm
        # La velocità del lettore (-10..10) diventa la durata dei suoni: 3 -> 0,77, 10 -> 0,5.
        cfg = self._piper_cfg(length_scale=1 / (1 + 0.1 * v) if v >= 0 else 1 - 0.1 * v)
        parti = list(piper.synthesize(pezzo, syn_config=cfg))
        if not parti:
            return None
        da = parti[0].sample_rate
        pcm = _ricampiona(_rifila(np.concatenate([np.frombuffer(c.audio_int16_bytes, np.int16) for c in parti]),
                                  da, respiro=respiro), da, hz)
        if fisso or len(pezzo) <= _PEZZO_CORTO:
            self._ricorda(chiave, pcm, fisso)
        return pcm

    def _ricorda(self, chiave: tuple[str, int, bool], pcm: np.ndarray, fisso: bool) -> None:
        if fisso:
            self._cache[chiave] = pcm
            return
        self._recenti[chiave] = pcm
        while len(self._recenti) > _RICORDA:
            self._recenti.popitem(last=False)  # il meno usato di recente

    def _scegli(self, com) -> list:
        """Le voci da provare, in ordine, come (gettone SAPI, motore): la voce del motore scelto
        (lettore.voce_onecore, _sapi5 o _sapi5_altre: il nome, o un pezzo del nome), poi le italiane del
        motore, le italiane degli altri motori (prima OneCore), le altre. Un motore senza voci ripiega su
        OneCore. Con Piper sono le voci di riserva, se il modello non parte: quelle di OneCore."""
        try:
            from .impostazioni import IMPOSTAZIONI

            if (cambiate := voci.migra(IMPOSTAZIONI, voci.elenco())):
                log.info("Earlier voice choices moved to the new engines: %s", ", ".join(cambiate))
        except Exception:
            log.exception("Cannot move the Windows voice chosen before")
        gettoni: dict[str, list] = {f: [] for f in voci.FAMIGLIE}
        for n, categoria in enumerate(_VOCI):
            try:
                cat = com.Dispatch("SAPI.SpObjectTokenCategory")
                cat.SetId(categoria, False)
                for t in cat.EnumerateTokens():
                    try:
                        produttore = t.GetAttribute("Vendor")
                    except Exception:
                        produttore = ""
                    gettoni[voci.famiglia(n, produttore)].append(t)
            except Exception:
                continue
        motore = leggi("lettore.motore")
        famiglia = motore if motore in voci.FAMIGLIE else "onecore"
        if not gettoni[famiglia]:
            log.warning("No voice for the engine %s: using Windows OneCore", famiglia)
            famiglia = "onecore" if gettoni["onecore"] else next((f for f in gettoni if gettoni[f]), famiglia)
        scelti = gettoni[famiglia]
        prima = []
        voluta = leggi(voci.FAMIGLIE[famiglia])
        if voluta:
            try:
                trovata = voci.trova([t.GetDescription() for t in scelti], voluta)
            except Exception:
                trovata = None
            if trovata is not None:
                prima = [scelti[trovata]]
            else:
                log.warning("The voice '%s' is not there: using the first voice of the language", voluta)

        def italiana(t) -> bool:  # della lingua di Grillo (grillo/languages): italiana se è l'italiano
            try:
                return is_voice_language(t.GetAttribute("Language").lower().split(";")[0])
            except Exception:
                return False

        ordine = [famiglia] + [f for f in voci.FAMIGLIE if f != famiglia]
        gruppi = [(famiglia, prima)] + [(f, [t for t in gettoni[f] if italiana(t)]) for f in ordine] \
            + [(f, [t for t in gettoni[f] if not italiana(t)]) for f in ordine]
        candidati, visti = [], set()
        for f, gruppo in gruppi:
            for t in gruppo:
                if (chiave := (f, _descrizione(t))) not in visti:
                    visti.add(chiave)
                    candidati.append((t, f))
        if candidati and not prima and not italiana(candidati[0][0]):
            log.warning("No Windows voice for the language: using the first of the engine")
        return candidati

    def _apri(self):
        """Il flusso audio: WASAPI a 48 kHz se c'è (pochi millisecondi), altrimenti quello predefinito."""
        if self.muta:
            return self._finto(22050), 22050, 22
        import sounddevice as sd

        prove = []
        for api in sd.query_hostapis():
            if "WASAPI" in api["name"] and api["default_output_device"] >= 0:
                prove.append((api["default_output_device"], 48000, 38, 2))  # 38 = 48 kHz, 16 bit, mono
        prove.append((None, 22050, 22, 1))                                   # 22 = 22 kHz, 16 bit, mono
        for device, hz, formato, canali in prove:
            try:
                flusso = sd.OutputStream(device=device, samplerate=hz, channels=canali, dtype="int16",
                                         latency="low", callback=self._suona)
                flusso.start()
                self._uscita = float(flusso.latency)
                return flusso, hz, formato
            except Exception as e:
                log.info("Audio output %s at %d Hz not available (%s)", device, hz, e)
        log.warning("No audio output: the reader stays silent")
        segnale_errore()
        return self._finto(22050), 22050, 22

    def _finto(self, hz: int):
        """Senza casse (o in prova): l'audio si consuma lo stesso al ritmo vero, così «sta parlando»
        e i tempi hanno lo stesso significato."""
        def consuma() -> None:
            out = np.zeros((hz // 100, 1), np.int16)
            while True:
                self._suona(out, len(out))
                time.sleep(0.01)

        threading.Thread(target=consuma, name="voce-muta", daemon=True).start()
        return None

    def _suona(self, out, frames, *_):
        """Chiamata dalla scheda audio ogni pochi millisecondi: consegna i prossimi campioni. Prima la
        lettura; la risposta dell'assistente solo quando la lettura tace."""
        finiti, partite = [], []
        with self._lock:
            attesa = None
            if len(self._audio):
                pezzo, self._audio = self._audio[:frames], self._audio[frames:]
                attesa, self._attesa = self._attesa, None
                for segno in self._segni:
                    if segno[0] < len(pezzo):
                        partite.append(segno[1])
                    segno[0] -= len(pezzo)
                if partite:
                    self._segni = [s for s in self._segni if s[0] >= 0]
            else:
                parti, manca = [], frames
                while self._ass and (manca or self._ass[0][1] is None):
                    n, pcm = self._ass[0]
                    if pcm is None:
                        self._ass.popleft()
                        finiti.append(n)
                        continue
                    parti.append(pcm[:manca])
                    if len(pcm) > manca:
                        self._ass[0][1] = pcm[manca:]
                        manca = 0
                    else:
                        manca -= len(pcm)
                        self._ass.popleft()
                pezzo = np.concatenate(parti) if parti else self._audio[:0]
        for n in finiti:
            self._detti.put((n, "finito"))
        for f in partite:
            try:
                f()
            except Exception:
                log.exception("al_via failed")
        if attesa:
            adesso = time.perf_counter()
            self.misure.append((attesa[0], (adesso - attesa[1] + self._uscita) * 1000))
            self.fasi.append((attesa[0], fasi(attesa[1], attesa[2], adesso, self._uscita)))
        out[:len(pezzo)] = pezzo[:, None]
        out[len(pezzo):] = 0


def _ricampiona(pcm: np.ndarray, da: int, a: int) -> np.ndarray:
    """Porta l'audio alla frequenza del flusso (Piper esce a 22 kHz, le casse vanno a 48). Nel
    dominio delle frequenze: non aggiunge il fruscio di un'interpolazione semplice, e su un pezzo
    di frase costa pochi millisecondi."""
    if da == a or not len(pcm):
        return pcm
    # Lunghezze comode per la trasformata (un blocco base per una potenza di due), con del silenzio
    # in coda: con una lunghezza qualsiasi lo stesso calcolo costa dieci volte tanto.
    comune = int(np.gcd(da, a))
    base, k = da // comune, 1
    while base * k < len(pcm):
        k *= 2
    dentro, fuori = base * k, a // comune * k
    spettro = np.fft.rfft(pcm.astype(np.float32), dentro)
    nuovo = np.zeros(fuori // 2 + 1, dtype=spettro.dtype)
    m = min(len(spettro), len(nuovo))
    nuovo[:m] = spettro[:m]
    onda = np.fft.irfft(nuovo, fuori)[:int(round(len(pcm) * a / da))] * (fuori / dentro)
    return np.clip(onda, -32768, 32767).astype(np.int16)


_SUONI = {  # (frequenza, millisecondi) uno dopo l'altro
    "ascolto": ((660, 60), (880, 70)),
    "penso": ((523, 70),),
    "errore": ((440, 110), (330, 160)),
    "fatto": ((880, 60),),
    "rotore": ((784, 50), (988, 60)),   # entrata nella modalità touchpad
}


def _suono(nome: str, hz: int) -> np.ndarray:
    """Toni brevi e morbidi, generati qui: niente file da distribuire."""
    parti = []
    for f, ms in _SUONI.get(nome, ((660, 60),)):
        t = np.arange(int(hz * ms / 1000)) / hz
        onda = np.sin(2 * np.pi * f * t) * 0.22 * 32767
        bordo = min(len(t) // 4, int(hz * 0.008))
        if bordo:
            rampa = np.linspace(0, 1, bordo)
            onda[:bordo] *= rampa
            onda[-bordo:] *= rampa[::-1]
        parti += [onda, np.zeros(int(hz * 0.015))]
    return np.concatenate(parti).astype(np.int16)


def _rifila(pcm: np.ndarray, hz: int, respiro: bool = True) -> np.ndarray:
    """Toglie il silenzio all'inizio (ritardo puro) e accorcia quello alla fine. Senza respiro:
    per un pezzo tagliato a metà frase, che deve attaccarsi al seguente."""
    forte = np.flatnonzero(np.abs(pcm) > _SOGLIA)
    if not len(forte):
        return pcm[:0]
    inizio = max(0, forte[0] - hz // 200)          # 5 ms prima del primo suono
    fine = min(len(pcm), forte[-1] + (hz // 12 if respiro else hz // 50))  # un respiro tra una frase e l'altra
    return pcm[inizio:fine]
