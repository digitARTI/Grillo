# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Ricevitori di quello che le applicazioni dicono direttamente a NVDA e a JAWS.

Alcune applicazioni (Sonarpad è il caso da cui si è partiti) non descrivono a Windows quello che
succede: chiamano il lettore di schermo che conoscono. Qui Grillo si mette al posto di chi
riceve, su due canali:
- «nvda»: il servizio locale a cui parla nvdaControllerClient.dll (vedi nativo/nvdactl/LEGGIMI.md);
- «jaws»: l'oggetto COM FreedomSci.JawsApi, chiamato per nome.
Tutti e due consegnano il testo a Ingresso, che lo mette nella coda del lettore.

In cima solo libreria standard: quello che è di Windows si carica dentro le funzioni, così la
logica si prova anche sul Mac (tests/test_receivers.py).
"""

import collections
import html
import logging
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger("grillo.receivers")

# Chi parla qui è un programma qualsiasi del PC, anche uno chiuso in un contenitore: quello che
# manda non è fidato. Ogni misura qui sotto è un limite a quanto può far lavorare o parlare Grillo.
LONG = 5000     # caratteri: oltre, il messaggio di un'app si taglia
RAW = 4 * LONG  # caratteri di un messaggio che si guardano prima di pulirlo: il resto si butta subito
LINE = 4 * RAW + 64  # byte di una riga del programma di NVDA (UTF-8: fino a 4 byte per carattere)
CHUNK = 300      # caratteri di un pezzo dato alla voce: fra un pezzo e l'altro un tasto la ferma
QUEUED = 20     # messaggi non ancora presi dal lettore: oltre, i nuovi si scartano
WAIT = 180.0   # secondi di voce delle app già in attesa oltre i quali non se ne accoda altra
CHARS_PER_SECOND = 15.0  # quanto dura, a spanne, un testo detto
DUPLICATE = 0.5   # secondi entro cui lo stesso testo arrivato dall'altro canale è lo stesso messaggio
NOTICE_EVERY = 5.0     # secondi fra due righe di diario sui messaggi scartati

# Caratteri di controllo e mezzi caratteri (surrogati spaiati, che non si possono né scrivere né dire).
_CONTROL = re.compile("[\x00-\x08\x0e-\x1f\x7f-\x9f\ud800-\udfff]")
_MARKUP = re.compile(r"<[^<>]*>")  # senza «<» dentro: su un testo pieno di «<» non torna mai indietro


def clean(text: str | None) -> str:
    """Il testo come si dice: senza caratteri di controllo, spazi compattati, al massimo LUNGO."""
    return " ".join(_CONTROL.sub("", (text or "")[:RAW]).split())[:LONG]


def _without_comments(text: str) -> str:
    """Via i commenti «<!-- ... -->» (uno non chiuso arriva fino in fondo). Una sola passata."""
    chunks, since = [], 0
    while True:
        begin = text.find("<!--", since)
        if begin < 0:
            chunks.append(text[since:])
            break
        chunks.append(text[since:begin])
        end = text.find("-->", begin + 4)
        if end < 0:
            break
        since = end + 3
    return " ".join(chunks)


def without_ssml(ssml: str | None) -> str:
    """Il testo di un messaggio SSML: via i marcatori, sciolte le entità. Non solleva su SSML rotto."""
    whole = ssml or ""
    text = whole[:RAW]
    if len(whole) > RAW:   # tagliato: un marcatore rimasto a metà in fondo non è testo da dire
        last = text.rfind("<")
        if last >= 0 and ">" not in text[last:]:
            text = text[:last]
    text = _without_comments(text).replace("<![CDATA[", " ").replace("]]>", " ")   # il contenuto di CDATA resta
    return clean(html.unescape(_MARKUP.sub(" ", text)))


def in_chunks(text: str, maximum: int = CHUNK) -> list[str]:
    """Un testo lungo diviso fra le parole in pezzi da dare alla voce uno per volta.

    La voce prepara un pezzo intero prima di poterlo interrompere: un messaggio di migliaia di
    caratteri senza punteggiatura la terrebbe occupata mezzo minuto anche dopo un tasto."""
    chunks: list[str] = []
    running = ""
    for word in text.split(" "):
        while len(word) > maximum:   # una «parola» più lunga di un pezzo: si spezza
            if running:
                chunks.append(running)
                running = ""
            chunks.append(word[:maximum])
            word = word[maximum:]
        if not word:
            continue
        if running and len(running) + 1 + len(word) > maximum:
            chunks.append(running)
            running = word
        else:
            running = f"{running} {word}" if running else word
    if running:
        chunks.append(running)
    return chunks


class Backlog:
    """Quanta voce delle app aspetta ancora di essere detta, stimata dalla lunghezza dei testi.

    Un messaggio si accetta se dietro non ci sono già più di ATTESA secondi: un'app che parla più
    in fretta di quanto si riesca a dire non accumula minuti di ritardo. Un messaggio lungo, da
    solo, passa. Quando la voce viene zittita (un tasto: cambia la sua generazione) si riparte da
    zero, e così quando la voce è ferma: la durata è una stima, e se ha già finito (o è spenta)
    in attesa non c'è niente. ATTESA è larga apposta: un'app che legge un testo lo manda un
    paragrafo per volta, tutto subito, e non deve perderne. Si usa solo dal thread del lettore."""

    def __init__(self, wait: float = WAIT, chars_per_second: float = CHARS_PER_SECOND):
        self.wait, self.chars_per_second = wait, chars_per_second
        self._end = 0.0
        self._generation: int | None = None

    def seconds(self, now: float) -> float:
        return max(0.0, self._end - now)

    def accept(self, text: str, now: float, generation: int, stop: bool = False) -> bool:
        """ferma: la voce in questo momento non sta dicendo né preparando niente."""
        if stop:
            self._end = now
        if generation != self._generation:
            self._generation, self._end = generation, now
        if self.seconds(now) > self.wait:
            return False
        self._end = max(self._end, now) + len(text) / self.chars_per_second
        return True


class Duplicates:
    """Riconosce lo stesso messaggio arrivato da tutti e due i canali (Sonarpad lo manda a entrambi).

    Lo stesso testo ripetuto sullo stesso canale non è un doppione: l'app l'ha detto due volte."""

    def __init__(self):
        self._when: dict[tuple[str, str], float] = {}  # (testo, canale) -> quando
        self._deadlines: collections.deque = collections.deque()  # (quando, chiave), in ordine di tempo
        self._lock = threading.Lock()

    def new(self, text: str, channel: str, t: float) -> bool:
        with self._lock:
            while self._deadlines and t - self._deadlines[0][0] >= DUPLICATE:
                when, key = self._deadlines.popleft()
                if self._when.get(key) == when:
                    del self._when[key]
            other = self._when.get((text, "jaws" if channel == "nvda" else "nvda"))
            if other is not None and t - other < DUPLICATE:
                return False
            self._when[(text, channel)] = t
            self._deadlines.append((t, (text, channel)))
            return True


def can_start(channel: str, processes: set[str], foreign_progid: bool) -> tuple[bool, str]:
    """Se il ricevitore di un canale può stare acceso, e perché no: davanti al lettore vero ci si fa da parte."""
    if channel == "nvda":
        if "nvda.exe" in processes:
            return False, "NVDA è aperto: i suoi messaggi restano a lui"
    elif "jfw.exe" in processes:
        return False, "JAWS è aperto: i suoi messaggi restano a lui"
    elif foreign_progid:
        return False, "FreedomSci.JawsApi è già registrato da un altro programma (JAWS installato)"
    return True, ""


_BRAILLE_STRING = re.compile(r'\s*BrailleString\s*\(\s*"((?:[^"\\]|\\.)*)"\s*\)\s*;?\s*', re.DOTALL)


def braille_string(call: str | None) -> str | None:
    """Il testo di una chiamata JAWS «BrailleString("...")» (RunFunction), o None se non è quella.
    Dentro le virgolette \\" e \\\\ valgono una virgoletta e una barra; il resto si prende così com'è."""
    if not isinstance(call, str) or len(call) > RAW + 64:
        return None
    m = _BRAILLE_STRING.fullmatch(call)
    if not m:
        return None
    return re.sub(r"\\(.)", r"\1", m.group(1), flags=re.DOTALL)


class Intake:
    """Il punto dove i due ricevitori consegnano il testo: da qui va nella coda del lettore.

    testo() arriva dai thread dei ricevitori (servizio RPC, COM); detto() dal thread del lettore."""

    def __init__(self, put: Callable[[tuple], None]):
        self._put = put
        self._duplicates = Duplicates()
        self._braille_duplicates = Duplicates()
        self._queued = 0
        self._discarded = 0
        self._notice_at = 0.0
        self._lock = threading.Lock()

    def text(self, raw: str | None, channel: str, ssml: bool = False) -> None:
        """ssml: grezzo è SSML, da cui togliere i marcatori (si fa qui, dopo il controllo della coda)."""
        self._deliver(raw, channel, "detto_da_app", without_ssml if ssml else clean, self._duplicates)

    def braille(self, raw: str | None, channel: str) -> None:
        """Un messaggio per la barra braille (brailleMessage di NVDA, BrailleString di JAWS): stessi limiti
        della voce, e la stessa coda."""
        self._deliver(raw, channel, "braille_da_app", clean, self._braille_duplicates)

    def _deliver(self, raw, channel: str, kind: str, cleaner, duplicates: "Duplicates") -> None:
        t = time.perf_counter()
        with self._lock:
            if self._queued >= QUEUED:   # prima di ogni altro lavoro: una raffica non deve costare
                self._discard(channel, t)
                return
        text = cleaner(raw)
        if not text or not duplicates.new(text, channel, t):
            return
        with self._lock:
            if self._queued >= QUEUED:
                self._discard(channel, t)
                return
            self._queued += 1
        self._put((kind, text, channel, t))

    def _discard(self, channel: str, t: float) -> None:
        """Una riga di diario ogni tanto, non una per messaggio: una raffica non deve riempirlo."""
        self._discarded += 1
        if t - self._notice_at >= NOTICE_EVERY:
            log.info("Troppi messaggi in attesa: scartati %d (l'ultimo da %s)", self._discarded, channel)
            self._notice_at, self._discarded = t, 0

    def spoken(self) -> None:
        """Il lettore ha preso un messaggio dalla coda: c'è posto per un altro."""
        with self._lock:
            self._queued = max(0, self._queued - 1)


# --- NVDA: il servizio sta in un programma figlio (nativo/nvdactl) ---------------------------

# Fuori da grillo\: un aggiornamento porta solo il codice e non può contenere programmi (aggiorna.py).
# In un'installazione fatta prima che esistesse non c'è: il ricevitore di NVDA resta spento, e lo dice
# una volta nel diario.
NVDACTL = Path(__file__).parent.parent / "nativo" / "grillo_nvdactl.exe"
READY = 5.0     # secondi che il figlio ha per dire «pronto»


class NvdaReceiver:
    """Avvia grillo_nvdactl.exe, che apre il servizio di NVDA, e legge quello che gli arriva.

    È un processo a parte perché Windows lascia il nome del servizio a chi l'ha aperto finché
    vive: per lasciarlo a NVDA vero bisogna chiuderlo (ferma). Se avvia() non riesce il perché
    sta in motivo: nel diario lo scrive il sorvegliante, una volta sola."""

    def __init__(self, intake: Intake, command: list[str] | None = None):
        self.intake = intake
        self.command = command or [str(NVDACTL)]
        self.reason = ""
        self._child: subprocess.Popen | None = None

    @property
    def active(self) -> bool:
        return self._child is not None and self._child.poll() is None

    def start(self) -> bool:
        self.stop()
        try:
            child = subprocess.Popen(
                self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            self.reason = f"non parte {self.command[0]} ({e.strerror or e})"
            return False
        before: list[bytes] = []
        reading = threading.Thread(target=lambda: before.append(child.stdout.readline(LINE)), daemon=True)
        reading.start()
        reading.join(READY)
        answer = clean(before[0].decode("utf-8", "replace"))[:80] if before else ""
        if answer.split(" ")[0] != "pronto":   # dopo «pronto» un programma più nuovo può aggiungere altro
            # «errore 1740»: il nome del servizio è di un altro processo (NVDA, un altro Grillo).
            self.reason = answer or "nessuna risposta dal programma"
            self._close(child)
            reading.join(1.0)
            if not reading.is_alive():
                child.stdout.close()
            return False
        self.reason = ""
        self._child = child
        threading.Thread(target=self._read, args=(child,), name="ricevitore-nvda", daemon=True).start()
        return True

    def _read(self, child: subprocess.Popen) -> None:
        """Una riga, un messaggio. Finisce quando il figlio chiude; se finisce per un errore il figlio
        si chiude lo stesso: non deve restare «attivo» un servizio che nessuno ascolta."""
        try:
            while True:
                raw_line = child.stdout.readline(LINE)
                if not raw_line:
                    break
                cut = not raw_line.endswith(b"\n")
                while cut:   # una riga oltre misura: il resto si legge e si butta
                    rest = child.stdout.readline(LINE)
                    cut = bool(rest) and not rest.endswith(b"\n")
                kind, _, text = raw_line.decode("utf-8", "replace").rstrip("\r\n").partition("\t")
                if kind == "testo":
                    self.intake.text(text, "nvda")
                elif kind == "ssml":
                    self.intake.text(text, "nvda", ssml=True)
                elif kind == "braille":   # da grillo_nvdactl.exe nuovo; quello vecchio non la manda
                    self.intake.braille(text, "nvda")
        except Exception as e:
            log.warning("Ricevitore di NVDA: lettura interrotta (%s)", type(e).__name__)
        finally:
            self._close(child)
            try:
                child.stdout.close()
            except OSError:
                pass

    def stop(self) -> None:
        child, self._child = self._child, None
        if child is not None:
            self._close(child)   # lo standard output lo chiude il thread che legge, quando arriva in fondo

    @staticmethod
    def _close(child: subprocess.Popen) -> None:
        """Chiude lo standard input (il figlio esce da solo) e, se non basta, lo termina."""
        try:
            child.stdin.close()
        except OSError:
            pass
        try:
            child.wait(1.0)
        except subprocess.TimeoutExpired:
            try:
                child.kill()
                child.wait(2.0)
            except (OSError, subprocess.TimeoutExpired):
                log.warning("Il programma di NVDA non si chiude (processo %s)", child.pid)


# --- JAWS: un oggetto COM servito da questo processo e registrato solo mentre è aperto ---------

PROGID_JAWS = "FreedomSci.JawsApi"
# Identificativo di classe di Grillo, non quello di JAWS: chi cerca l'oggetto per nome lo trova,
# e con chi lo cerca per identificativo (per caricare la DLL di JAWS) non ci si spaccia per lei.
CLSID_GRILLO_JAWS = "{284CC687-5472-4502-9835-D9F3BB167048}"
_CLASSES = "Software\\Classes\\"
_VOLATILE = 1    # REG_OPTION_VOLATILE: la chiave sparisce alla chiusura della sessione

# Dove consegnano gli oggetti creati da pywin32 (uno per processo). None: il ricevitore è spento,
# e gli oggetti che un'applicazione tiene ancora da prima rispondono «non riuscito».
_jaws_intake: Intake | None = None


class JawsObject:
    """Quello che le applicazioni vedono come FreedomSci.JawsApi, chiamato per nome (IDispatch)."""

    _public_methods_ = ["SayString", "StopSpeech", "RunFunction", "RunScript", "Enable", "Disable"]

    def SayString(self, text=None, bFlush=True):
        # Vero anche con il testo vuoto: Sonarpad lo usa per sapere se JAWS c'è. bFlush si ignora:
        # i ricevitori non interrompono mai quello che Grillo sta dicendo.
        intake = _jaws_intake
        if intake is None:
            return False   # Grillo si è fatto da parte: per chi tiene ancora l'oggetto, JAWS qui non c'è
        try:
            intake.text(None if text is None else str(text)[:RAW], "jaws")
        except Exception as e:
            log.warning("Ricevitore di JAWS: messaggio non letto (%s)", type(e).__name__)
        return True

    def StopSpeech(self):
        return None

    def RunFunction(self, name=None):   # di qui passa il braille: BrailleString("...")
        intake = _jaws_intake
        if intake is None:
            return False
        try:
            text = braille_string(None if name is None else str(name)[:RAW + 64])
            if text is not None:
                intake.braille(text, "jaws")
        except Exception as e:
            log.warning("Ricevitore di JAWS: braille non letto (%s)", type(e).__name__)
        return True

    def RunScript(self, name=None):
        return _jaws_intake is not None

    def Enable(self, without_hooks=False):
        return _jaws_intake is not None

    def Disable(self):
        return _jaws_intake is not None


def create_jaws_object() -> JawsObject:
    """Chiamata da pywin32 quando un'applicazione chiede l'oggetto: il suo nome sta nel registro
    (chiave PythonCOM), perché pywin32 non lascia scrivere in Python la fabbrica di classe."""
    return JawsObject()


def _progid_of(root) -> str | None:
    """L'identificativo di classe a cui punta FreedomSci.JawsApi sotto una radice del registro."""
    import winreg

    try:
        with winreg.OpenKey(root, _CLASSES + PROGID_JAWS + "\\CLSID") as key:
            return str(winreg.QueryValueEx(key, "")[0])
    except OSError:
        return None


def foreign_progid() -> bool:
    """FreedomSci.JawsApi è registrato da un altro programma (JAWS installato)?"""
    import winreg

    of_all = _progid_of(winreg.HKEY_LOCAL_MACHINE)
    mine = _progid_of(winreg.HKEY_CURRENT_USER)
    return of_all is not None or (mine is not None and mine.upper() != CLSID_GRILLO_JAWS)


def remove_registration() -> None:
    """Toglie dal registro dell'utente le chiavi di Grillo per JAWS; se non ci sono non è un errore.

    Si chiama alla chiusura, all'avvio (i resti di una caduta) e dalla disinstallazione."""
    import winreg

    keys = ["CLSID\\" + CLSID_GRILLO_JAWS + "\\PythonCOM", "CLSID\\" + CLSID_GRILLO_JAWS]
    mine = _progid_of(winreg.HKEY_CURRENT_USER)
    if mine is not None and mine.upper() == CLSID_GRILLO_JAWS:   # il nome si toglie solo se è il nostro
        keys = [PROGID_JAWS + "\\CLSID", PROGID_JAWS] + keys
    for key in keys:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, _CLASSES + key)
        except OSError:
            pass


class JawsReceiver:
    """Serve FreedomSci.JawsApi da questo processo finché è avviato.

    Nel registro c'è solo il nome che porta al nostro identificativo di classe, senza un comando
    per avviare l'oggetto: se il lettore non c'è (chiuso, o caduto con le chiavi rimaste) chi lo
    cerca riceve subito «classe non registrata», senza aspettare. Se avvia() non riesce il perché
    sta in motivo: nel diario lo scrive il sorvegliante, una volta sola."""

    def __init__(self, intake: Intake):
        self.intake = intake
        self.active = False
        self.reason = ""
        self._enough = threading.Event()
        self._thread: threading.Thread | None = None

    @staticmethod
    def _register() -> None:
        import ctypes
        import winreg

        advapi = ctypes.WinDLL("advapi32", use_last_error=True)
        # La chiave che contiene gli identificativi di classe dell'utente deve esistere e restare:
        # creata qui sotto come volatile, sparirebbe alla chiusura della sessione con dentro le
        # registrazioni degli altri programmi.
        winreg.CloseKey(winreg.CreateKey(winreg.HKEY_CURRENT_USER, _CLASSES + "CLSID"))
        name = "Grillo: messaggi destinati a JAWS"
        # PythonCOM dice a pywin32 che cosa creare; non c'è LocalServer32, quindi niente da avviare.
        for below, value in ((PROGID_JAWS, name), (PROGID_JAWS + "\\CLSID", CLSID_GRILLO_JAWS),
                              ("CLSID\\" + CLSID_GRILLO_JAWS, name),
                              ("CLSID\\" + CLSID_GRILLO_JAWS + "\\PythonCOM", __name__ + ".create_jaws_object")):
            key = ctypes.c_void_p()
            outcome = advapi.RegCreateKeyExW(
                ctypes.c_void_p(winreg.HKEY_CURRENT_USER), ctypes.c_wchar_p(_CLASSES + below), 0, None,
                _VOLATILE, winreg.KEY_WRITE, None, ctypes.byref(key), None)
            if outcome:
                raise OSError(outcome, f"RegCreateKeyExW {below}")
            data = ctypes.create_unicode_buffer(value)
            outcome = advapi.RegSetValueExW(key, None, 0, winreg.REG_SZ, data, ctypes.sizeof(data))
            advapi.RegCloseKey(key)
            if outcome:
                raise OSError(outcome, f"RegSetValueExW {below}")

    def start(self) -> bool:
        self.stop()
        if self._thread is not None:
            # Il thread di prima non è ancora uscito: partendo ora, quando esce toglierebbe dal
            # registro le chiavi appena scritte. Si riprova al prossimo giro.
            self.reason = "la chiusura di prima non è ancora finita"
            return False
        ready_flag = threading.Event()
        self._enough = threading.Event()
        self._thread = threading.Thread(target=self._serve, args=(ready_flag, self._enough), name="ricevitore-jaws",
                                        daemon=True)
        self._thread.start()
        ready_flag.wait(5.0)
        if not self.active and not self.reason:
            self.reason = "COM non ha risposto in tempo"
        return self.active

    def _serve(self, ready_flag: threading.Event, enough: threading.Event) -> None:
        """Registra la fabbrica e resta vivo: le chiamate arrivano sui thread di COM."""
        global _jaws_intake
        try:
            # pythoncom, quando si carica, inizializza COM sul thread che lo carica: se nessuno ha
            # scelto (nel lettore lo fa eventi.py) qui si vuole multithread, altrimenti questo thread
            # diventa un appartamento senza coda dei messaggi e chi chiama resta appeso.
            sys.coinit_flags = getattr(sys, "coinit_flags", 0)
            import pythoncom

            pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)
            try:
                remove_registration()
                try:
                    self._register()
                    factory = pythoncom.MakePyFactory(CLSID_GRILLO_JAWS)
                    token = pythoncom.CoRegisterClassObject(
                        CLSID_GRILLO_JAWS, factory, pythoncom.CLSCTX_LOCAL_SERVER, pythoncom.REGCLS_MULTIPLEUSE)
                except Exception:
                    remove_registration()   # niente chiavi a metà: nessuno le servirebbe
                    raise
                try:
                    _jaws_intake = self.intake
                    self.reason = ""
                    self.active = True
                    ready_flag.set()
                    enough.wait()
                finally:
                    self.active = False
                    if _jaws_intake is self.intake:
                        _jaws_intake = None
                    pythoncom.CoRevokeClassObject(token)
                    remove_registration()
            finally:
                pythoncom.CoUninitialize()
        except Exception as e:
            self.reason = f"{type(e).__name__}: {e}"[:200]
            log.debug("Ricevitore di JAWS non attivo", exc_info=True)
        finally:
            ready_flag.set()

    def stop(self) -> None:
        global _jaws_intake
        if _jaws_intake is self.intake:
            _jaws_intake = None   # subito: chi tiene ancora un oggetto smette di parlare a Grillo
        self._enough.set()
        if self._thread is not None:
            self._thread.join(3.0)
            if not self._thread.is_alive():
                self._thread = None


# --- il sorvegliante: tiene accesi i ricevitori che possono esserlo ------------------------

EVERY = 0.5       # secondi fra un controllo e l'altro: NVDA, quando parte, deve trovare il suo nome libero
JAWS_EVERY = 2.0  # per JAWS basta meno spesso: se è installato il suo nome non lo prendiamo mai
RETRY = 60.0   # il massimo fra due tentativi di accendere un ricevitore che non parte
STABLE = 60.0   # acceso da tanto: se cade si riparte dall'attesa più corta

_toolhelp = None  # (kernel32, la struttura): si prepara una volta sola


def open_processes(session: int | None = None) -> set[str]:
    """I nomi (minuscoli) dei programmi aperti in questa sessione. Con l'elenco di Windows: pochi millisecondi.

    Solo questa sessione (sessione si passa nelle prove): il lettore di un altro utente collegato
    allo stesso PC ha il suo servizio e il suo registro, e non è un motivo per farsi da parte.
    Un programma di cui non si riesce a sapere la sessione si conta: meglio farsi da parte per niente."""
    global _toolhelp
    import ctypes
    from ctypes import wintypes

    if _toolhelp is None:
        class Speaker(ctypes.Structure):   # PROCESSENTRY32W
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                        ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wintypes.DWORD),
                        ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                        ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD),
                        ("szExeFile", wintypes.WCHAR * 260)]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel32.Process32FirstW.argtypes = kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Speaker)]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.ProcessIdToSessionId.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
        _toolhelp = (kernel32, Speaker)
    kernel32, Speaker = _toolhelp
    say = wintypes.DWORD()
    if session is None and kernel32.ProcessIdToSessionId(kernel32.GetCurrentProcessId(), ctypes.byref(say)):
        session = say.value
    photo = kernel32.CreateToolhelp32Snapshot(2, 0)   # TH32CS_SNAPPROCESS
    if photo in (None, wintypes.HANDLE(-1).value):
        return set()
    names, voice = set(), Speaker()
    voice.dwSize = ctypes.sizeof(Speaker)
    try:
        goes = kernel32.Process32FirstW(photo, ctypes.byref(voice))
        while goes:
            if (session is None or not kernel32.ProcessIdToSessionId(voice.th32ProcessID, ctypes.byref(say))
                    or say.value == session):
                names.add(voice.szExeFile.lower())
            goes = kernel32.Process32NextW(photo, ctypes.byref(voice))
    finally:
        kernel32.CloseHandle(photo)
    return names


class Receivers:
    """I due ricevitori e chi li sorveglia: accesi se l'utente li vuole e il lettore vero non c'è.

    Ogni canale ha il suo thread e il suo blocco: l'avvio lento di uno non ritarda il controllo
    dell'altro (NVDA, quando parte, deve trovare libero il nome del suo servizio).
    vuole(canale) legge l'impostazione; processi, progid_altrui, orologio e fabbriche (chi
    costruisce il ricevitore di ogni canale) si passano solo nelle prove. Con ogni=0 non parte
    nessun thread: i controlli si fanno chiamando passo()."""

    def __init__(self, put: Callable[[tuple], None], wants: Callable[[str], bool],
                 processes: Callable[[], set[str]] | None = None, each: float = EVERY,
                 factories: dict[str, Callable[[Intake], object]] | None = None,
                 foreign_progid: Callable[[], bool] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.intake = Intake(put)
        self._wants = wants
        self._processes = processes or open_processes
        self._foreign = foreign_progid or globals()["progid_altrui"]
        self._clock = clock
        self._factories = factories or {"nvda": NvdaReceiver, "jaws": JawsReceiver}
        channels = list(self._factories)
        self._receivers: dict[str, object | None] = dict.fromkeys(channels)
        self._locks = {channel: threading.Lock() for channel in channels}
        self._started = dict.fromkeys(channels, False)        # l'abbiamo acceso noi e non l'abbiamo spento
        self._started_at = dict.fromkeys(channels, 0.0)
        self._wait = dict.fromkeys(channels, 0.0)      # quanto si aspetta prima di riprovare: raddoppia
        self._retry_at = dict.fromkeys(channels, 0.0)
        self._state: dict[str, str] = {}   # l'ultimo stato scritto nel diario, per non ripeterlo
        self._closed = threading.Event()
        if each > 0:
            for channel in channels:
                # Misurato: un elenco dei programmi costa circa 2 ms; così i due canali insieme
                # stanno sotto l'1% di un core.
                step = max(each, JAWS_EVERY) if channel == "jaws" else each
                threading.Thread(target=self._run, args=(channel, step), name=f"ricevitori-{channel}",
                                 daemon=True).start()

    def _run(self, channel: str, each: float) -> None:
        while not self._closed.is_set():
            self.step_of(channel)
            self._closed.wait(each)

    def active_ones(self) -> set[str]:
        return {channel for channel, r in self._receivers.items() if r is not None and r.active}

    def step(self) -> None:
        for channel in self._receivers:
            self.step_of(channel)

    def step_of(self, channel: str) -> None:
        """Un controllo di un canale. Non solleva mai: un ricevitore rotto non ferma l'altro né il lettore."""
        with self._locks[channel]:
            if self._closed.is_set():
                return
            try:
                self._check(channel, self._processes())
            except Exception as e:
                self._failed(channel, f"errore ({type(e).__name__}: {e})"[:200])

    def _check(self, channel: str, open_ones: set[str]) -> None:
        receiver = self._receivers[channel]
        on = receiver is not None and receiver.active
        now = self._clock()
        if self._started[channel] and not on:   # era acceso e non lo è più: è caduto da solo
            self._started[channel] = False
            self._failed(channel, "si è chiuso da solo")
        if not self._wants(channel):
            can, reason = False, "spento nelle impostazioni"
        else:
            # Il registro si guarda solo per JAWS, e solo da spento: da acceso il nome è il nostro.
            can, reason = can_start(channel, open_ones, channel == "jaws" and not on and self._foreign())
        if not can:
            if on:
                receiver.stop()
            self._started[channel] = False
            self._wait[channel] = self._retry_at[channel] = 0.0   # quando si potrà, si riparte subito
            self._log_note(channel, reason, "Ricevitore «%s» spento: %s", channel, reason)
        elif on:
            if now - self._started_at[channel] > STABLE:
                self._wait[channel] = 0.0
        elif now >= self._retry_at[channel]:
            if receiver is None:
                receiver = self._receivers[channel] = self._factories[channel](self.intake)
            if receiver.start():
                self._started[channel], self._started_at[channel] = True, now
                self._log_note(channel, "acceso", "Ricevitore «%s» acceso", channel)
            else:
                self._failed(channel, getattr(receiver, "reason", "") or "non parte")

    def _failed(self, channel: str, reason: str) -> None:
        """Si riprova, ma sempre più di rado: un ricevitore che non può partire (il programma manca,
        il nome è di un altro) non deve riempire il diario né avviare un processo ogni mezzo secondo."""
        self._wait[channel] = min(RETRY, max(EVERY, self._wait[channel] * 2))
        self._retry_at[channel] = self._clock() + self._wait[channel]
        self._log_note(channel, "fallito: " + reason, "Ricevitore «%s» non acceso: %s (si riprova)", channel, reason)

    def _log_note(self, channel: str, state: str, message: str, *arguments) -> None:
        if self._state.get(channel) != state:   # una riga a ogni cambio, non a ogni giro
            self._state[channel] = state
            log.info(message, *arguments)

    def close(self) -> None:
        self._closed.set()
        for channel in self._receivers:
            with self._locks[channel]:
                receiver = self._receivers[channel]   # letto qui dentro: un giro in corso può averlo appena creato
                self._started[channel] = False
                if receiver is not None:
                    try:
                        receiver.stop()
                    except Exception as e:
                        log.warning("Ricevitore «%s» non chiuso bene: %s", channel, e)
