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
logica si prova anche sul Mac (tests/test_ricevitori.py).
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

log = logging.getLogger("grillo.ricevitori")

# Chi parla qui è un programma qualsiasi del PC, anche uno chiuso in un contenitore: quello che
# manda non è fidato. Ogni misura qui sotto è un limite a quanto può far lavorare o parlare Grillo.
LUNGO = 5000     # caratteri: oltre, il messaggio di un'app si taglia
GREZZO = 4 * LUNGO  # caratteri di un messaggio che si guardano prima di pulirlo: il resto si butta subito
RIGA = 4 * GREZZO + 64  # byte di una riga del programma di NVDA (UTF-8: fino a 4 byte per carattere)
PEZZO = 300      # caratteri di un pezzo dato alla voce: fra un pezzo e l'altro un tasto la ferma
IN_CODA = 20     # messaggi non ancora presi dal lettore: oltre, i nuovi si scartano
ATTESA = 180.0   # secondi di voce delle app già in attesa oltre i quali non se ne accoda altra
CAR_AL_SECONDO = 15.0  # quanto dura, a spanne, un testo detto
DOPPIONE = 0.5   # secondi entro cui lo stesso testo arrivato dall'altro canale è lo stesso messaggio
AVVISO = 5.0     # secondi fra due righe di diario sui messaggi scartati

# Caratteri di controllo e mezzi caratteri (surrogati spaiati, che non si possono né scrivere né dire).
_CONTROLLO = re.compile("[\x00-\x08\x0e-\x1f\x7f-\x9f\ud800-\udfff]")
_MARCATORE = re.compile(r"<[^<>]*>")  # senza «<» dentro: su un testo pieno di «<» non torna mai indietro


def pulisci(testo: str | None) -> str:
    """Il testo come si dice: senza caratteri di controllo, spazi compattati, al massimo LUNGO."""
    return " ".join(_CONTROLLO.sub("", (testo or "")[:GREZZO]).split())[:LUNGO]


def _senza_commenti(testo: str) -> str:
    """Via i commenti «<!-- ... -->» (uno non chiuso arriva fino in fondo). Una sola passata."""
    pezzi, da = [], 0
    while True:
        inizio = testo.find("<!--", da)
        if inizio < 0:
            pezzi.append(testo[da:])
            break
        pezzi.append(testo[da:inizio])
        fine = testo.find("-->", inizio + 4)
        if fine < 0:
            break
        da = fine + 3
    return " ".join(pezzi)


def senza_ssml(ssml: str | None) -> str:
    """Il testo di un messaggio SSML: via i marcatori, sciolte le entità. Non solleva su SSML rotto."""
    intero = ssml or ""
    testo = intero[:GREZZO]
    if len(intero) > GREZZO:   # tagliato: un marcatore rimasto a metà in fondo non è testo da dire
        ultimo = testo.rfind("<")
        if ultimo >= 0 and ">" not in testo[ultimo:]:
            testo = testo[:ultimo]
    testo = _senza_commenti(testo).replace("<![CDATA[", " ").replace("]]>", " ")   # il contenuto di CDATA resta
    return pulisci(html.unescape(_MARCATORE.sub(" ", testo)))


def a_pezzi(testo: str, massimo: int = PEZZO) -> list[str]:
    """Un testo lungo diviso fra le parole in pezzi da dare alla voce uno per volta.

    La voce prepara un pezzo intero prima di poterlo interrompere: un messaggio di migliaia di
    caratteri senza punteggiatura la terrebbe occupata mezzo minuto anche dopo un tasto."""
    pezzi: list[str] = []
    corrente = ""
    for parola in testo.split(" "):
        while len(parola) > massimo:   # una «parola» più lunga di un pezzo: si spezza
            if corrente:
                pezzi.append(corrente)
                corrente = ""
            pezzi.append(parola[:massimo])
            parola = parola[massimo:]
        if not parola:
            continue
        if corrente and len(corrente) + 1 + len(parola) > massimo:
            pezzi.append(corrente)
            corrente = parola
        else:
            corrente = f"{corrente} {parola}" if corrente else parola
    if corrente:
        pezzi.append(corrente)
    return pezzi


class Arretrato:
    """Quanta voce delle app aspetta ancora di essere detta, stimata dalla lunghezza dei testi.

    Un messaggio si accetta se dietro non ci sono già più di ATTESA secondi: un'app che parla più
    in fretta di quanto si riesca a dire non accumula minuti di ritardo. Un messaggio lungo, da
    solo, passa. Quando la voce viene zittita (un tasto: cambia la sua generazione) si riparte da
    zero, e così quando la voce è ferma: la durata è una stima, e se ha già finito (o è spenta)
    in attesa non c'è niente. ATTESA è larga apposta: un'app che legge un testo lo manda un
    paragrafo per volta, tutto subito, e non deve perderne. Si usa solo dal thread del lettore."""

    def __init__(self, attesa: float = ATTESA, car_al_secondo: float = CAR_AL_SECONDO):
        self.attesa, self.car_al_secondo = attesa, car_al_secondo
        self._fine = 0.0
        self._generazione: int | None = None

    def secondi(self, adesso: float) -> float:
        return max(0.0, self._fine - adesso)

    def accetta(self, testo: str, adesso: float, generazione: int, ferma: bool = False) -> bool:
        """ferma: la voce in questo momento non sta dicendo né preparando niente."""
        if ferma:
            self._fine = adesso
        if generazione != self._generazione:
            self._generazione, self._fine = generazione, adesso
        if self.secondi(adesso) > self.attesa:
            return False
        self._fine = max(self._fine, adesso) + len(testo) / self.car_al_secondo
        return True


class Doppioni:
    """Riconosce lo stesso messaggio arrivato da tutti e due i canali (Sonarpad lo manda a entrambi).

    Lo stesso testo ripetuto sullo stesso canale non è un doppione: l'app l'ha detto due volte."""

    def __init__(self):
        self._quando: dict[tuple[str, str], float] = {}  # (testo, canale) -> quando
        self._scadenze: collections.deque = collections.deque()  # (quando, chiave), in ordine di tempo
        self._blocco = threading.Lock()

    def nuovo(self, testo: str, canale: str, t: float) -> bool:
        with self._blocco:
            while self._scadenze and t - self._scadenze[0][0] >= DOPPIONE:
                quando, chiave = self._scadenze.popleft()
                if self._quando.get(chiave) == quando:
                    del self._quando[chiave]
            altro = self._quando.get((testo, "jaws" if canale == "nvda" else "nvda"))
            if altro is not None and t - altro < DOPPIONE:
                return False
            self._quando[(testo, canale)] = t
            self._scadenze.append((t, (testo, canale)))
            return True


def puo_partire(canale: str, processi: set[str], progid_altrui: bool) -> tuple[bool, str]:
    """Se il ricevitore di un canale può stare acceso, e perché no: davanti al lettore vero ci si fa da parte."""
    if canale == "nvda":
        if "nvda.exe" in processi:
            return False, "NVDA è aperto: i suoi messaggi restano a lui"
    elif "jfw.exe" in processi:
        return False, "JAWS è aperto: i suoi messaggi restano a lui"
    elif progid_altrui:
        return False, "FreedomSci.JawsApi è già registrato da un altro programma (JAWS installato)"
    return True, ""


_BRAILLE_STRING = re.compile(r'\s*BrailleString\s*\(\s*"((?:[^"\\]|\\.)*)"\s*\)\s*;?\s*', re.DOTALL)


def braille_string(chiamata: str | None) -> str | None:
    """Il testo di una chiamata JAWS «BrailleString("...")» (RunFunction), o None se non è quella.
    Dentro le virgolette \\" e \\\\ valgono una virgoletta e una barra; il resto si prende così com'è."""
    if not isinstance(chiamata, str) or len(chiamata) > GREZZO + 64:
        return None
    m = _BRAILLE_STRING.fullmatch(chiamata)
    if not m:
        return None
    return re.sub(r"\\(.)", r"\1", m.group(1), flags=re.DOTALL)


class Ingresso:
    """Il punto dove i due ricevitori consegnano il testo: da qui va nella coda del lettore.

    testo() arriva dai thread dei ricevitori (servizio RPC, COM); detto() dal thread del lettore."""

    def __init__(self, metti: Callable[[tuple], None]):
        self._metti = metti
        self._doppioni = Doppioni()
        self._doppioni_braille = Doppioni()
        self._in_coda = 0
        self._scartati = 0
        self._avviso_a = 0.0
        self._blocco = threading.Lock()

    def testo(self, grezzo: str | None, canale: str, ssml: bool = False) -> None:
        """ssml: grezzo è SSML, da cui togliere i marcatori (si fa qui, dopo il controllo della coda)."""
        self._consegna(grezzo, canale, "detto_da_app", senza_ssml if ssml else pulisci, self._doppioni)

    def braille(self, grezzo: str | None, canale: str) -> None:
        """Un messaggio per la barra braille (brailleMessage di NVDA, BrailleString di JAWS): stessi limiti
        della voce, e la stessa coda."""
        self._consegna(grezzo, canale, "braille_da_app", pulisci, self._doppioni_braille)

    def _consegna(self, grezzo, canale: str, tipo: str, pulitore, doppioni: "Doppioni") -> None:
        t = time.perf_counter()
        with self._blocco:
            if self._in_coda >= IN_CODA:   # prima di ogni altro lavoro: una raffica non deve costare
                self._scarta(canale, t)
                return
        testo = pulitore(grezzo)
        if not testo or not doppioni.nuovo(testo, canale, t):
            return
        with self._blocco:
            if self._in_coda >= IN_CODA:
                self._scarta(canale, t)
                return
            self._in_coda += 1
        self._metti((tipo, testo, canale, t))

    def _scarta(self, canale: str, t: float) -> None:
        """Una riga di diario ogni tanto, non una per messaggio: una raffica non deve riempirlo."""
        self._scartati += 1
        if t - self._avviso_a >= AVVISO:
            log.info("Troppi messaggi in attesa: scartati %d (l'ultimo da %s)", self._scartati, canale)
            self._avviso_a, self._scartati = t, 0

    def detto(self) -> None:
        """Il lettore ha preso un messaggio dalla coda: c'è posto per un altro."""
        with self._blocco:
            self._in_coda = max(0, self._in_coda - 1)


# --- NVDA: il servizio sta in un programma figlio (nativo/nvdactl) ---------------------------

# Fuori da grillo\: un aggiornamento porta solo il codice e non può contenere programmi (aggiorna.py).
# In un'installazione fatta prima che esistesse non c'è: il ricevitore di NVDA resta spento, e lo dice
# una volta nel diario.
NVDACTL = Path(__file__).parent.parent / "nativo" / "grillo_nvdactl.exe"
PRONTO = 5.0     # secondi che il figlio ha per dire «pronto»


class RicevitoreNvda:
    """Avvia grillo_nvdactl.exe, che apre il servizio di NVDA, e legge quello che gli arriva.

    È un processo a parte perché Windows lascia il nome del servizio a chi l'ha aperto finché
    vive: per lasciarlo a NVDA vero bisogna chiuderlo (ferma). Se avvia() non riesce il perché
    sta in motivo: nel diario lo scrive il sorvegliante, una volta sola."""

    def __init__(self, ingresso: Ingresso, comando: list[str] | None = None):
        self.ingresso = ingresso
        self.comando = comando or [str(NVDACTL)]
        self.motivo = ""
        self._figlio: subprocess.Popen | None = None

    @property
    def attivo(self) -> bool:
        return self._figlio is not None and self._figlio.poll() is None

    def avvia(self) -> bool:
        self.ferma()
        try:
            figlio = subprocess.Popen(
                self.comando, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            self.motivo = f"non parte {self.comando[0]} ({e.strerror or e})"
            return False
        prima: list[bytes] = []
        lettura = threading.Thread(target=lambda: prima.append(figlio.stdout.readline(RIGA)), daemon=True)
        lettura.start()
        lettura.join(PRONTO)
        risposta = pulisci(prima[0].decode("utf-8", "replace"))[:80] if prima else ""
        if risposta.split(" ")[0] != "pronto":   # dopo «pronto» un programma più nuovo può aggiungere altro
            # «errore 1740»: il nome del servizio è di un altro processo (NVDA, un altro Grillo).
            self.motivo = risposta or "nessuna risposta dal programma"
            self._chiudi(figlio)
            lettura.join(1.0)
            if not lettura.is_alive():
                figlio.stdout.close()
            return False
        self.motivo = ""
        self._figlio = figlio
        threading.Thread(target=self._leggi, args=(figlio,), name="ricevitore-nvda", daemon=True).start()
        return True

    def _leggi(self, figlio: subprocess.Popen) -> None:
        """Una riga, un messaggio. Finisce quando il figlio chiude; se finisce per un errore il figlio
        si chiude lo stesso: non deve restare «attivo» un servizio che nessuno ascolta."""
        try:
            while True:
                grezza = figlio.stdout.readline(RIGA)
                if not grezza:
                    break
                tagliata = not grezza.endswith(b"\n")
                while tagliata:   # una riga oltre misura: il resto si legge e si butta
                    resto = figlio.stdout.readline(RIGA)
                    tagliata = bool(resto) and not resto.endswith(b"\n")
                tipo, _, testo = grezza.decode("utf-8", "replace").rstrip("\r\n").partition("\t")
                if tipo == "testo":
                    self.ingresso.testo(testo, "nvda")
                elif tipo == "ssml":
                    self.ingresso.testo(testo, "nvda", ssml=True)
                elif tipo == "braille":   # da grillo_nvdactl.exe nuovo; quello vecchio non la manda
                    self.ingresso.braille(testo, "nvda")
        except Exception as e:
            log.warning("Ricevitore di NVDA: lettura interrotta (%s)", type(e).__name__)
        finally:
            self._chiudi(figlio)
            try:
                figlio.stdout.close()
            except OSError:
                pass

    def ferma(self) -> None:
        figlio, self._figlio = self._figlio, None
        if figlio is not None:
            self._chiudi(figlio)   # lo standard output lo chiude il thread che legge, quando arriva in fondo

    @staticmethod
    def _chiudi(figlio: subprocess.Popen) -> None:
        """Chiude lo standard input (il figlio esce da solo) e, se non basta, lo termina."""
        try:
            figlio.stdin.close()
        except OSError:
            pass
        try:
            figlio.wait(1.0)
        except subprocess.TimeoutExpired:
            try:
                figlio.kill()
                figlio.wait(2.0)
            except (OSError, subprocess.TimeoutExpired):
                log.warning("Il programma di NVDA non si chiude (processo %s)", figlio.pid)


# --- JAWS: un oggetto COM servito da questo processo e registrato solo mentre è aperto ---------

PROGID_JAWS = "FreedomSci.JawsApi"
# Identificativo di classe di Grillo, non quello di JAWS: chi cerca l'oggetto per nome lo trova,
# e con chi lo cerca per identificativo (per caricare la DLL di JAWS) non ci si spaccia per lei.
CLSID_GRILLO_JAWS = "{284CC687-5472-4502-9835-D9F3BB167048}"
_CLASSI = "Software\\Classes\\"
_VOLATILE = 1    # REG_OPTION_VOLATILE: la chiave sparisce alla chiusura della sessione

# Dove consegnano gli oggetti creati da pywin32 (uno per processo). None: il ricevitore è spento,
# e gli oggetti che un'applicazione tiene ancora da prima rispondono «non riuscito».
_ingresso_jaws: Ingresso | None = None


class OggettoJaws:
    """Quello che le applicazioni vedono come FreedomSci.JawsApi, chiamato per nome (IDispatch)."""

    _public_methods_ = ["SayString", "StopSpeech", "RunFunction", "RunScript", "Enable", "Disable"]

    def SayString(self, testo=None, bFlush=True):
        # Vero anche con il testo vuoto: Sonarpad lo usa per sapere se JAWS c'è. bFlush si ignora:
        # i ricevitori non interrompono mai quello che Grillo sta dicendo.
        ingresso = _ingresso_jaws
        if ingresso is None:
            return False   # Grillo si è fatto da parte: per chi tiene ancora l'oggetto, JAWS qui non c'è
        try:
            ingresso.testo(None if testo is None else str(testo)[:GREZZO], "jaws")
        except Exception as e:
            log.warning("Ricevitore di JAWS: messaggio non letto (%s)", type(e).__name__)
        return True

    def StopSpeech(self):
        return None

    def RunFunction(self, nome=None):   # di qui passa il braille: BrailleString("...")
        ingresso = _ingresso_jaws
        if ingresso is None:
            return False
        try:
            testo = braille_string(None if nome is None else str(nome)[:GREZZO + 64])
            if testo is not None:
                ingresso.braille(testo, "jaws")
        except Exception as e:
            log.warning("Ricevitore di JAWS: braille non letto (%s)", type(e).__name__)
        return True

    def RunScript(self, nome=None):
        return _ingresso_jaws is not None

    def Enable(self, senza_ganci=False):
        return _ingresso_jaws is not None

    def Disable(self):
        return _ingresso_jaws is not None


def crea_oggetto_jaws() -> OggettoJaws:
    """Chiamata da pywin32 quando un'applicazione chiede l'oggetto: il suo nome sta nel registro
    (chiave PythonCOM), perché pywin32 non lascia scrivere in Python la fabbrica di classe."""
    return OggettoJaws()


def _progid_di(radice) -> str | None:
    """L'identificativo di classe a cui punta FreedomSci.JawsApi sotto una radice del registro."""
    import winreg

    try:
        with winreg.OpenKey(radice, _CLASSI + PROGID_JAWS + "\\CLSID") as chiave:
            return str(winreg.QueryValueEx(chiave, "")[0])
    except OSError:
        return None


def progid_altrui() -> bool:
    """FreedomSci.JawsApi è registrato da un altro programma (JAWS installato)?"""
    import winreg

    di_tutti = _progid_di(winreg.HKEY_LOCAL_MACHINE)
    mio = _progid_di(winreg.HKEY_CURRENT_USER)
    return di_tutti is not None or (mio is not None and mio.upper() != CLSID_GRILLO_JAWS)


def togli_registrazione() -> None:
    """Toglie dal registro dell'utente le chiavi di Grillo per JAWS; se non ci sono non è un errore.

    Si chiama alla chiusura, all'avvio (i resti di una caduta) e dalla disinstallazione."""
    import winreg

    chiavi = ["CLSID\\" + CLSID_GRILLO_JAWS + "\\PythonCOM", "CLSID\\" + CLSID_GRILLO_JAWS]
    mio = _progid_di(winreg.HKEY_CURRENT_USER)
    if mio is not None and mio.upper() == CLSID_GRILLO_JAWS:   # il nome si toglie solo se è il nostro
        chiavi = [PROGID_JAWS + "\\CLSID", PROGID_JAWS] + chiavi
    for chiave in chiavi:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, _CLASSI + chiave)
        except OSError:
            pass


class RicevitoreJaws:
    """Serve FreedomSci.JawsApi da questo processo finché è avviato.

    Nel registro c'è solo il nome che porta al nostro identificativo di classe, senza un comando
    per avviare l'oggetto: se il lettore non c'è (chiuso, o caduto con le chiavi rimaste) chi lo
    cerca riceve subito «classe non registrata», senza aspettare. Se avvia() non riesce il perché
    sta in motivo: nel diario lo scrive il sorvegliante, una volta sola."""

    def __init__(self, ingresso: Ingresso):
        self.ingresso = ingresso
        self.attivo = False
        self.motivo = ""
        self._basta = threading.Event()
        self._thread: threading.Thread | None = None

    @staticmethod
    def _registra() -> None:
        import ctypes
        import winreg

        advapi = ctypes.WinDLL("advapi32", use_last_error=True)
        # La chiave che contiene gli identificativi di classe dell'utente deve esistere e restare:
        # creata qui sotto come volatile, sparirebbe alla chiusura della sessione con dentro le
        # registrazioni degli altri programmi.
        winreg.CloseKey(winreg.CreateKey(winreg.HKEY_CURRENT_USER, _CLASSI + "CLSID"))
        nome = "Grillo: messaggi destinati a JAWS"
        # PythonCOM dice a pywin32 che cosa creare; non c'è LocalServer32, quindi niente da avviare.
        for sotto, valore in ((PROGID_JAWS, nome), (PROGID_JAWS + "\\CLSID", CLSID_GRILLO_JAWS),
                              ("CLSID\\" + CLSID_GRILLO_JAWS, nome),
                              ("CLSID\\" + CLSID_GRILLO_JAWS + "\\PythonCOM", __name__ + ".crea_oggetto_jaws")):
            chiave = ctypes.c_void_p()
            esito = advapi.RegCreateKeyExW(
                ctypes.c_void_p(winreg.HKEY_CURRENT_USER), ctypes.c_wchar_p(_CLASSI + sotto), 0, None,
                _VOLATILE, winreg.KEY_WRITE, None, ctypes.byref(chiave), None)
            if esito:
                raise OSError(esito, f"RegCreateKeyExW {sotto}")
            dati = ctypes.create_unicode_buffer(valore)
            esito = advapi.RegSetValueExW(chiave, None, 0, winreg.REG_SZ, dati, ctypes.sizeof(dati))
            advapi.RegCloseKey(chiave)
            if esito:
                raise OSError(esito, f"RegSetValueExW {sotto}")

    def avvia(self) -> bool:
        self.ferma()
        if self._thread is not None:
            # Il thread di prima non è ancora uscito: partendo ora, quando esce toglierebbe dal
            # registro le chiavi appena scritte. Si riprova al prossimo giro.
            self.motivo = "la chiusura di prima non è ancora finita"
            return False
        pronto = threading.Event()
        self._basta = threading.Event()
        self._thread = threading.Thread(target=self._servi, args=(pronto, self._basta), name="ricevitore-jaws",
                                        daemon=True)
        self._thread.start()
        pronto.wait(5.0)
        if not self.attivo and not self.motivo:
            self.motivo = "COM non ha risposto in tempo"
        return self.attivo

    def _servi(self, pronto: threading.Event, basta: threading.Event) -> None:
        """Registra la fabbrica e resta vivo: le chiamate arrivano sui thread di COM."""
        global _ingresso_jaws
        try:
            # pythoncom, quando si carica, inizializza COM sul thread che lo carica: se nessuno ha
            # scelto (nel lettore lo fa eventi.py) qui si vuole multithread, altrimenti questo thread
            # diventa un appartamento senza coda dei messaggi e chi chiama resta appeso.
            sys.coinit_flags = getattr(sys, "coinit_flags", 0)
            import pythoncom

            pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)
            try:
                togli_registrazione()
                try:
                    self._registra()
                    fabbrica = pythoncom.MakePyFactory(CLSID_GRILLO_JAWS)
                    gettone = pythoncom.CoRegisterClassObject(
                        CLSID_GRILLO_JAWS, fabbrica, pythoncom.CLSCTX_LOCAL_SERVER, pythoncom.REGCLS_MULTIPLEUSE)
                except Exception:
                    togli_registrazione()   # niente chiavi a metà: nessuno le servirebbe
                    raise
                try:
                    _ingresso_jaws = self.ingresso
                    self.motivo = ""
                    self.attivo = True
                    pronto.set()
                    basta.wait()
                finally:
                    self.attivo = False
                    if _ingresso_jaws is self.ingresso:
                        _ingresso_jaws = None
                    pythoncom.CoRevokeClassObject(gettone)
                    togli_registrazione()
            finally:
                pythoncom.CoUninitialize()
        except Exception as e:
            self.motivo = f"{type(e).__name__}: {e}"[:200]
            log.debug("Ricevitore di JAWS non attivo", exc_info=True)
        finally:
            pronto.set()

    def ferma(self) -> None:
        global _ingresso_jaws
        if _ingresso_jaws is self.ingresso:
            _ingresso_jaws = None   # subito: chi tiene ancora un oggetto smette di parlare a Grillo
        self._basta.set()
        if self._thread is not None:
            self._thread.join(3.0)
            if not self._thread.is_alive():
                self._thread = None


# --- il sorvegliante: tiene accesi i ricevitori che possono esserlo ------------------------

OGNI = 0.5       # secondi fra un controllo e l'altro: NVDA, quando parte, deve trovare il suo nome libero
OGNI_JAWS = 2.0  # per JAWS basta meno spesso: se è installato il suo nome non lo prendiamo mai
RIPROVA = 60.0   # il massimo fra due tentativi di accendere un ricevitore che non parte
STABILE = 60.0   # acceso da tanto: se cade si riparte dall'attesa più corta

_toolhelp = None  # (kernel32, la struttura): si prepara una volta sola


def processi_aperti(sessione: int | None = None) -> set[str]:
    """I nomi (minuscoli) dei programmi aperti in questa sessione. Con l'elenco di Windows: pochi millisecondi.

    Solo questa sessione (sessione si passa nelle prove): il lettore di un altro utente collegato
    allo stesso PC ha il suo servizio e il suo registro, e non è un motivo per farsi da parte.
    Un programma di cui non si riesce a sapere la sessione si conta: meglio farsi da parte per niente."""
    global _toolhelp
    import ctypes
    from ctypes import wintypes

    if _toolhelp is None:
        class Voce(ctypes.Structure):   # PROCESSENTRY32W
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                        ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wintypes.DWORD),
                        ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                        ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD),
                        ("szExeFile", wintypes.WCHAR * 260)]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel32.Process32FirstW.argtypes = kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Voce)]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.ProcessIdToSessionId.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
        _toolhelp = (kernel32, Voce)
    kernel32, Voce = _toolhelp
    di = wintypes.DWORD()
    if sessione is None and kernel32.ProcessIdToSessionId(kernel32.GetCurrentProcessId(), ctypes.byref(di)):
        sessione = di.value
    foto = kernel32.CreateToolhelp32Snapshot(2, 0)   # TH32CS_SNAPPROCESS
    if foto in (None, wintypes.HANDLE(-1).value):
        return set()
    nomi, voce = set(), Voce()
    voce.dwSize = ctypes.sizeof(Voce)
    try:
        va = kernel32.Process32FirstW(foto, ctypes.byref(voce))
        while va:
            if (sessione is None or not kernel32.ProcessIdToSessionId(voce.th32ProcessID, ctypes.byref(di))
                    or di.value == sessione):
                nomi.add(voce.szExeFile.lower())
            va = kernel32.Process32NextW(foto, ctypes.byref(voce))
    finally:
        kernel32.CloseHandle(foto)
    return nomi


class Ricevitori:
    """I due ricevitori e chi li sorveglia: accesi se l'utente li vuole e il lettore vero non c'è.

    Ogni canale ha il suo thread e il suo blocco: l'avvio lento di uno non ritarda il controllo
    dell'altro (NVDA, quando parte, deve trovare libero il nome del suo servizio).
    vuole(canale) legge l'impostazione; processi, progid_altrui, orologio e fabbriche (chi
    costruisce il ricevitore di ogni canale) si passano solo nelle prove. Con ogni=0 non parte
    nessun thread: i controlli si fanno chiamando passo()."""

    def __init__(self, metti: Callable[[tuple], None], vuole: Callable[[str], bool],
                 processi: Callable[[], set[str]] | None = None, ogni: float = OGNI,
                 fabbriche: dict[str, Callable[[Ingresso], object]] | None = None,
                 progid_altrui: Callable[[], bool] | None = None,
                 orologio: Callable[[], float] = time.monotonic):
        self.ingresso = Ingresso(metti)
        self._vuole = vuole
        self._processi = processi or processi_aperti
        self._altrui = progid_altrui or globals()["progid_altrui"]
        self._orologio = orologio
        self._fabbriche = fabbriche or {"nvda": RicevitoreNvda, "jaws": RicevitoreJaws}
        canali = list(self._fabbriche)
        self._ricevitori: dict[str, object | None] = dict.fromkeys(canali)
        self._blocchi = {canale: threading.Lock() for canale in canali}
        self._su = dict.fromkeys(canali, False)        # l'abbiamo acceso noi e non l'abbiamo spento
        self._acceso_a = dict.fromkeys(canali, 0.0)
        self._attesa = dict.fromkeys(canali, 0.0)      # quanto si aspetta prima di riprovare: raddoppia
        self._riprova_a = dict.fromkeys(canali, 0.0)
        self._stato: dict[str, str] = {}   # l'ultimo stato scritto nel diario, per non ripeterlo
        self._chiuso = threading.Event()
        if ogni > 0:
            for canale in canali:
                # Misurato: un elenco dei programmi costa circa 2 ms; così i due canali insieme
                # stanno sotto l'1% di un core.
                passo = max(ogni, OGNI_JAWS) if canale == "jaws" else ogni
                threading.Thread(target=self._gira, args=(canale, passo), name=f"ricevitori-{canale}",
                                 daemon=True).start()

    def _gira(self, canale: str, ogni: float) -> None:
        while not self._chiuso.is_set():
            self.passo_di(canale)
            self._chiuso.wait(ogni)

    def attivi(self) -> set[str]:
        return {canale for canale, r in self._ricevitori.items() if r is not None and r.attivo}

    def passo(self) -> None:
        for canale in self._ricevitori:
            self.passo_di(canale)

    def passo_di(self, canale: str) -> None:
        """Un controllo di un canale. Non solleva mai: un ricevitore rotto non ferma l'altro né il lettore."""
        with self._blocchi[canale]:
            if self._chiuso.is_set():
                return
            try:
                self._controlla(canale, self._processi())
            except Exception as e:
                self._fallito(canale, f"errore ({type(e).__name__}: {e})"[:200])

    def _controlla(self, canale: str, aperti: set[str]) -> None:
        ricevitore = self._ricevitori[canale]
        acceso = ricevitore is not None and ricevitore.attivo
        adesso = self._orologio()
        if self._su[canale] and not acceso:   # era acceso e non lo è più: è caduto da solo
            self._su[canale] = False
            self._fallito(canale, "si è chiuso da solo")
        if not self._vuole(canale):
            puo, motivo = False, "spento nelle impostazioni"
        else:
            # Il registro si guarda solo per JAWS, e solo da spento: da acceso il nome è il nostro.
            puo, motivo = puo_partire(canale, aperti, canale == "jaws" and not acceso and self._altrui())
        if not puo:
            if acceso:
                ricevitore.ferma()
            self._su[canale] = False
            self._attesa[canale] = self._riprova_a[canale] = 0.0   # quando si potrà, si riparte subito
            self._nota(canale, motivo, "Ricevitore «%s» spento: %s", canale, motivo)
        elif acceso:
            if adesso - self._acceso_a[canale] > STABILE:
                self._attesa[canale] = 0.0
        elif adesso >= self._riprova_a[canale]:
            if ricevitore is None:
                ricevitore = self._ricevitori[canale] = self._fabbriche[canale](self.ingresso)
            if ricevitore.avvia():
                self._su[canale], self._acceso_a[canale] = True, adesso
                self._nota(canale, "acceso", "Ricevitore «%s» acceso", canale)
            else:
                self._fallito(canale, getattr(ricevitore, "motivo", "") or "non parte")

    def _fallito(self, canale: str, motivo: str) -> None:
        """Si riprova, ma sempre più di rado: un ricevitore che non può partire (il programma manca,
        il nome è di un altro) non deve riempire il diario né avviare un processo ogni mezzo secondo."""
        self._attesa[canale] = min(RIPROVA, max(OGNI, self._attesa[canale] * 2))
        self._riprova_a[canale] = self._orologio() + self._attesa[canale]
        self._nota(canale, "fallito: " + motivo, "Ricevitore «%s» non acceso: %s (si riprova)", canale, motivo)

    def _nota(self, canale: str, stato: str, messaggio: str, *argomenti) -> None:
        if self._stato.get(canale) != stato:   # una riga a ogni cambio, non a ogni giro
            self._stato[canale] = stato
            log.info(messaggio, *argomenti)

    def chiudi(self) -> None:
        self._chiuso.set()
        for canale in self._ricevitori:
            with self._blocchi[canale]:
                ricevitore = self._ricevitori[canale]   # letto qui dentro: un giro in corso può averlo appena creato
                self._su[canale] = False
                if ricevitore is not None:
                    try:
                        ricevitore.ferma()
                    except Exception as e:
                        log.warning("Ricevitore «%s» non chiuso bene: %s", canale, e)
