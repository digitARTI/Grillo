# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""La modalità touchpad: le dita sul touchpad di precisione diventano gesti del rotore (gesti.py).

Finché è accesa:
- i gesti di Windows sul touchpad (tocco, tocco e trascina, tocco a due dita, scorrimento, zoom)
  sono spenti con SPI_SETTOUCHPADPARAMETERS, perché Chrome ed Edge li leggono senza passare dal
  mouse. Com'erano prima sta anche in %APPDATA%\\Grillo\\touchpad_ripristino.json: se Grillo cade,
  al prossimo avvio del lettore ripristina_se_serve() li rimette;
- un hook del mouse a basso livello scarta movimenti, clic e rotella (del touchpad e del mouse:
  Windows non dice in modo affidabile da dove arrivano);
- Raw Input (pagina 0x0D, uso 0x05) dà i contatti, che hid.dll decodifica.

Raw Input e la decodifica in un thread suo, con una finestra solo-messaggi; il hook del mouse in un
altro thread che non fa altro che aspettare i messaggi: se fosse occupato a decodificare, Windows
potrebbe staccarlo in silenzio (LowLevelHooksTimeout) e i tocchi arriverebbero all'applicazione.
Se il processo cade, Windows toglie da sé il hook e la registrazione: non si resta mai col mouse bloccato.

La decodifica è in due parti: le chiamate HidP_* (_Dispositivo) estraggono da ogni rapporto i
valori di ogni collezione-dito; Montaggio, senza Windows, ne fa i quadri di dita normalizzate,
anche quando un quadro arriva in più rapporti (il «modo ibrido» dei touchpad di precisione).
"""

import ctypes
import json
import logging
import os
import sys
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .gesti import Dita

log = logging.getLogger("grillo.touchpad")

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
hid = ctypes.WinDLL("hid")

VUOLE_11 = "La modalità touchpad vuole Windows 11"
NIENTE_TOUCHPAD = "Nessun touchpad di precisione: il rotore si usa da tastiera"

_SPI_GET, _SPI_SET = 0x00AE, 0x00AF            # SPI_GETTOUCHPADPARAMETERS, SPI_SETTOUCHPADPARAMETERS
_SPIF_SENDCHANGE = 0x02                       # senza SPIF_UPDATEINIFILE: il profilo dell'utente non si tocca
# I gesti di Windows spenti durante la modalità (nomi dei campi di TOUCHPAD_PARAMETERS).
GESTI_WINDOWS = ("tapEnabled", "tapAndDragEnabled", "twoFingerTapEnabled", "panEnabled", "zoomEnabled")

_WH_MOUSE_LL = 14
_WM_INPUT, _WM_QUIT = 0x00FF, 0x0012
_RIDEV_REMOVE, _RIDEV_INPUTSINK = 0x00000001, 0x00000100
_RID_INPUT, _RIDI_PREPARSEDDATA, _RIM_TYPEHID = 0x10000003, 0x20000005, 2
_HWND_MESSAGE = -3
_HIDP_INPUT, _HIDP_OK = 0, 0x00110000
_PAGINA_DIGITALIZZATORE, _PAGINA_GENERICA = 0x0D, 0x01
_TOUCHPAD, _X, _Y, _PUNTA, _FIDUCIA, _ID_CONTATTO, _CONTEGGIO = 0x05, 0x30, 0x31, 0x42, 0x47, 0x51, 0x54
_LLMHF_INJECTED = 0x01                        # nell'hook del mouse: evento mandato da un programma (anche da Grillo)
_ATTESA = 5.0                                 # secondi che accendi() aspetta il thread


class TOUCHPAD_PARAMETERS(ctypes.Structure):
    """TOUCHPAD_PARAMETERS versione 1 (winuser.h, Windows 11)."""
    _fields_ = [("versionNumber", wintypes.UINT), ("maxSupportedContacts", wintypes.UINT),
                ("legacyTouchpadFeatures", ctypes.c_int),
                ("touchpadPresent", ctypes.c_uint, 1), ("legacyTouchpadPresent", ctypes.c_uint, 1),
                ("externalMousePresent", ctypes.c_uint, 1), ("touchpadEnabled", ctypes.c_uint, 1),
                ("touchpadActive", ctypes.c_uint, 1), ("feedbackSupported", ctypes.c_uint, 1),
                ("clickForceSupported", ctypes.c_uint, 1), ("Reserved1", ctypes.c_uint, 25),
                ("allowActiveWhenMousePresent", ctypes.c_uint, 1), ("feedbackEnabled", ctypes.c_uint, 1),
                ("tapEnabled", ctypes.c_uint, 1), ("tapAndDragEnabled", ctypes.c_uint, 1),
                ("twoFingerTapEnabled", ctypes.c_uint, 1), ("rightClickZoneEnabled", ctypes.c_uint, 1),
                ("mouseAccelSettingHonored", ctypes.c_uint, 1), ("panEnabled", ctypes.c_uint, 1),
                ("zoomEnabled", ctypes.c_uint, 1), ("scrollDirectionReversed", ctypes.c_uint, 1),
                ("Reserved2", ctypes.c_uint, 22),
                ("sensitivityLevel", ctypes.c_int), ("cursorSpeed", wintypes.UINT),
                ("feedbackIntensity", wintypes.UINT), ("clickForceSensitivity", wintypes.UINT),
                ("rightClickZoneWidth", wintypes.UINT), ("rightClickZoneHeight", wintypes.UINT)]


class HIDP_CAPS(ctypes.Structure):
    _fields_ = [("Usage", wintypes.USHORT), ("UsagePage", wintypes.USHORT),
                ("InputReportByteLength", wintypes.USHORT), ("OutputReportByteLength", wintypes.USHORT),
                ("FeatureReportByteLength", wintypes.USHORT), ("Reserved", wintypes.USHORT * 17),
                ("NumberLinkCollectionNodes", wintypes.USHORT), ("NumberInputButtonCaps", wintypes.USHORT),
                ("NumberInputValueCaps", wintypes.USHORT), ("NumberInputDataIndices", wintypes.USHORT),
                ("NumberOutputButtonCaps", wintypes.USHORT), ("NumberOutputValueCaps", wintypes.USHORT),
                ("NumberOutputDataIndices", wintypes.USHORT), ("NumberFeatureButtonCaps", wintypes.USHORT),
                ("NumberFeatureValueCaps", wintypes.USHORT), ("NumberFeatureDataIndices", wintypes.USHORT)]


class HIDP_VALUE_CAPS(ctypes.Structure):
    # Dell'unione Range/NotRange servono solo i primi due campi: Usage (o UsageMin) e UsageMax.
    _fields_ = [("UsagePage", wintypes.USHORT), ("ReportID", ctypes.c_ubyte), ("IsAlias", ctypes.c_ubyte),
                ("BitField", wintypes.USHORT), ("LinkCollection", wintypes.USHORT),
                ("LinkUsage", wintypes.USHORT), ("LinkUsagePage", wintypes.USHORT),
                ("IsRange", ctypes.c_ubyte), ("IsStringRange", ctypes.c_ubyte),
                ("IsDesignatorRange", ctypes.c_ubyte), ("IsAbsolute", ctypes.c_ubyte),
                ("HasNull", ctypes.c_ubyte), ("Reserved", ctypes.c_ubyte),
                ("BitSize", wintypes.USHORT), ("ReportCount", wintypes.USHORT),
                ("Reserved2", wintypes.USHORT * 5), ("UnitsExp", wintypes.ULONG), ("Units", wintypes.ULONG),
                ("LogicalMin", wintypes.LONG), ("LogicalMax", wintypes.LONG),
                ("PhysicalMin", wintypes.LONG), ("PhysicalMax", wintypes.LONG),
                ("UsageMin", wintypes.USHORT), ("UsageMax", wintypes.USHORT), ("_resto", wintypes.USHORT * 6)]


class _RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", wintypes.USHORT), ("usUsage", wintypes.USHORT), ("dwFlags", wintypes.DWORD),
                ("hwndTarget", wintypes.HWND)]


class _RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("dwType", wintypes.DWORD), ("dwSize", wintypes.DWORD), ("hDevice", wintypes.HANDLE),
                ("wParam", wintypes.WPARAM)]


HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, ctypes.c_void_p, wintypes.DWORD]
user32.SetWindowsHookExW.restype = ctypes.c_void_p
user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = ctypes.c_ssize_t
user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                                   ctypes.c_void_p, ctypes.c_void_p]
user32.CreateWindowExW.restype = ctypes.c_void_p
user32.DestroyWindow.argtypes = [ctypes.c_void_p]
user32.GetRawInputData.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, ctypes.POINTER(wintypes.UINT),
                                   wintypes.UINT]
user32.GetRawInputData.restype = wintypes.UINT
user32.GetRawInputDeviceInfoW.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p,
                                          ctypes.POINTER(wintypes.UINT)]
user32.GetRawInputDeviceInfoW.restype = wintypes.UINT
kernel32.GetModuleHandleW.restype = ctypes.c_void_p
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]
hid.HidP_GetCaps.restype = ctypes.c_long
hid.HidP_GetValueCaps.argtypes = [ctypes.c_int, ctypes.POINTER(HIDP_VALUE_CAPS), ctypes.POINTER(wintypes.USHORT),
                                  ctypes.c_void_p]
hid.HidP_GetValueCaps.restype = ctypes.c_long
hid.HidP_GetUsageValue.argtypes = [ctypes.c_int, wintypes.USHORT, wintypes.USHORT, wintypes.USHORT,
                                   ctypes.POINTER(wintypes.ULONG), ctypes.c_void_p, ctypes.c_void_p, wintypes.ULONG]
hid.HidP_GetUsageValue.restype = ctypes.c_long
hid.HidP_GetUsages.argtypes = [ctypes.c_int, wintypes.USHORT, wintypes.USHORT, ctypes.POINTER(wintypes.USHORT),
                               ctypes.POINTER(wintypes.ULONG), ctypes.c_void_p, ctypes.c_void_p, wintypes.ULONG]
hid.HidP_GetUsages.restype = ctypes.c_long
hid.HidP_GetSpecificButtonCaps.argtypes = [ctypes.c_int, wintypes.USHORT, wintypes.USHORT, wintypes.USHORT,
                                           ctypes.c_void_p, ctypes.POINTER(wintypes.USHORT), ctypes.c_void_p]
hid.HidP_GetSpecificButtonCaps.restype = ctypes.c_long
_DIM_BUTTON_CAPS = 72                         # sizeof(HIDP_BUTTON_CAPS): serve solo sapere se c'è


# --- i gesti di Windows e il file di ripristino ---------------------------------------------

def _file() -> Path:
    appdata = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    return appdata / "Grillo" / "touchpad_ripristino.json"


def _leggi_parametri() -> TOUCHPAD_PARAMETERS | None:
    p = TOUCHPAD_PARAMETERS()
    p.versionNumber = 1
    if not user32.SystemParametersInfoW(_SPI_GET, ctypes.sizeof(p), ctypes.byref(p), 0):
        return None
    return p


def _scrivi_parametri(p: TOUCHPAD_PARAMETERS) -> bool:
    return bool(user32.SystemParametersInfoW(_SPI_SET, ctypes.sizeof(p), ctypes.byref(p), _SPIF_SENDCHANGE))


def _spegni_gesti() -> dict[str, bool]:
    """Salva com'erano i gesti di Windows (anche nel file), poi li spegne. OSError se non si può:
    in quel caso non è cambiato niente."""
    if _file().exists():
        # Un ripristino rimasto indietro: va fatto prima, altrimenti si salverebbero i gesti già spenti al posto
        # di quelli veri. Se non riesce, il file (con i valori veri) resta e la modalità non parte.
        ripristina_se_serve()
        if _file().exists():
            raise OSError("Gesti del touchpad di una volta precedente non rimessi")
    p = _leggi_parametri()
    if p is None:
        raise OSError("Impostazioni del touchpad non lette")
    salvati = {n: bool(getattr(p, n)) for n in GESTI_WINDOWS}
    _file().parent.mkdir(parents=True, exist_ok=True)
    _file().write_text(json.dumps(salvati), encoding="utf-8")  # prima di cambiarli: se si cade dopo, si rimettono
    for n in GESTI_WINDOWS:
        setattr(p, n, 0)
    if not _scrivi_parametri(p):
        _file().unlink(missing_ok=True)
        raise OSError("Impostazioni del touchpad non cambiate")
    return salvati


def _rimetti(salvati: dict) -> bool:
    """Rimette i gesti com'erano e toglie il file. Solo quei campi: il resto può averlo cambiato l'utente.
    Se Windows non risponde il file resta, e ci si riprova al prossimo avvio."""
    p = _leggi_parametri()
    if p is None:
        log.error("Gesti del touchpad non rimessi: impostazioni non lette")
        return False
    for n in GESTI_WINDOWS:
        if n in salvati:
            setattr(p, n, int(bool(salvati[n])))
    if not _scrivi_parametri(p):
        log.error("Gesti del touchpad non rimessi")
        return False
    _file().unlink(missing_ok=True)
    log.info("Gesti del touchpad rimessi com'erano")
    return True


def ripristina_se_serve() -> bool:
    """All'avvio del lettore: se Grillo è caduto in modalità touchpad, rimette i gesti di Windows."""
    f = _file()
    if not f.exists():
        return False
    try:
        salvati = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(salvati, dict):
            raise ValueError("non è un dizionario")
    except (OSError, ValueError):
        log.exception("File di ripristino del touchpad rovinato: lo tolgo")
        f.unlink(missing_ok=True)
        return False
    return _rimetti(salvati)


def disponibile() -> str | None:
    """None se la modalità touchpad si può usare, altrimenti la frase che dice perché no."""
    if sys.getwindowsversion().build < 22000:
        return VUOLE_11
    p = _leggi_parametri()
    if p is None or not p.touchpadPresent:
        return NIENTE_TOUCHPAD
    return None


# --- dai valori di un rapporto alle dita (senza Windows) ------------------------------------

@dataclass
class Contatto:
    """I valori di una collezione-dito di un rapporto, e i limiti logici di X e Y (min x, max x, min y, max y).
    fiducia falsa: il touchpad dice che non è un dito (il palmo appoggiato); chi non la dà vale sempre vera."""
    id: int
    punta: bool
    x: int
    y: int
    limiti: tuple[int, int, int, int]
    fiducia: bool = True


def _normale(v: int, minimo: int, massimo: int) -> float:
    if massimo <= minimo:
        return 0.0
    return min(1.0, max(0.0, (v - minimo) / (massimo - minimo)))


class Montaggio:
    """Mette insieme i rapporti in quadri. Il primo rapporto di un quadro porta il conteggio dei
    contatti; se sono più delle collezioni-dito del rapporto, i successivi hanno conteggio 0 e
    portano il resto (modo ibrido). Le collezioni oltre il conteggio non valgono."""

    def __init__(self):
        self._attesi = 0
        self._visti = 0
        self._dita: Dita = {}

    def rapporto(self, conteggio: int | None, contatti: list[Contatto]) -> Dita | None:
        """Le dita del quadro, quando è completo; None se aspetta altri rapporti (o se il rapporto
        è una continuazione senza inizio). conteggio None: il dispositivo non lo dà, ogni rapporto
        è un quadro intero."""
        if conteggio is None:
            self._attesi = 0
            return self._dita_di(contatti)
        if conteggio > 0:
            self._attesi, self._visti, self._dita = conteggio, 0, {}
        elif not self._attesi:
            return None
        quanti = min(len(contatti), self._attesi - self._visti)
        self._dita.update(self._dita_di(contatti[:quanti]))
        self._visti += quanti
        if self._visti < self._attesi:
            return None
        self._attesi = 0
        return self._dita

    @staticmethod
    def _dita_di(contatti: list[Contatto]) -> Dita:
        return {c.id: (_normale(c.x, c.limiti[0], c.limiti[1]), _normale(c.y, c.limiti[2], c.limiti[3]))
                for c in contatti if c.punta and c.fiducia}


# --- dai rapporti HID ai valori (hid.dll) ----------------------------------------------------

def _copre(c: HIDP_VALUE_CAPS, pagina: int, uso: int) -> bool:
    if c.UsagePage != pagina:
        return False
    return c.UsageMin <= uso <= c.UsageMax if c.IsRange else c.UsageMin == uso


class _Dispositivo:
    """Un touchpad visto da Raw Input: i dati preparati di hid.dll e le sue collezioni-dito."""

    def __init__(self, h: int):
        n = wintypes.UINT(0)
        user32.GetRawInputDeviceInfoW(h, _RIDI_PREPARSEDDATA, None, ctypes.byref(n))
        self._pp = ctypes.create_string_buffer(n.value)
        if not n.value or user32.GetRawInputDeviceInfoW(h, _RIDI_PREPARSEDDATA, self._pp, ctypes.byref(n)) in (
                0, 0xFFFFFFFF):
            raise OSError("Dati del touchpad non letti")
        caps = HIDP_CAPS()
        if hid.HidP_GetCaps(self._pp, ctypes.byref(caps)) != _HIDP_OK:
            raise OSError("HidP_GetCaps non riuscita")
        quanti = wintypes.USHORT(caps.NumberInputValueCaps)
        valori = (HIDP_VALUE_CAPS * max(1, quanti.value))()
        if hid.HidP_GetValueCaps(_HIDP_INPUT, valori, ctypes.byref(quanti), self._pp) != _HIDP_OK:
            raise OSError("HidP_GetValueCaps non riuscita")
        valori = valori[:quanti.value]
        self.conteggio = next((c.LinkCollection for c in valori if _copre(c, _PAGINA_DIGITALIZZATORE, _CONTEGGIO)),
                              None)
        # Le collezioni-dito: quelle che hanno una X. Nell'ordine del rapporto. (lc, limiti, dà la fiducia)
        self.dita: list[tuple[int, tuple[int, int, int, int], bool]] = []
        for lc in sorted({c.LinkCollection for c in valori if _copre(c, _PAGINA_GENERICA, _X)}):
            x = next(c for c in valori if c.LinkCollection == lc and _copre(c, _PAGINA_GENERICA, _X))
            y = next((c for c in valori if c.LinkCollection == lc and _copre(c, _PAGINA_GENERICA, _Y)), None)
            if y is not None:
                self.dita.append((lc, (x.LogicalMin, x.LogicalMax, y.LogicalMin, y.LogicalMax), self._ha(lc, _FIDUCIA)))
        if not self.dita:
            raise OSError("Nessuna collezione-dito nel touchpad")
        for lc, (x0, x1, y0, y1), con_fiducia in self.dita:  # per la prova dal vivo: un touchpad nuovo, una volta
            log.info("Touchpad %#x, collezione-dito %d: x da %d a %d, y da %d a %d%s", h, lc, x0, x1, y0, y1,
                     ", con fiducia" if con_fiducia else "")
        self.montaggio = Montaggio()

    def _ha(self, lc: int, uso: int) -> bool:
        """La collezione ha questo pulsante del digitalizzatore (per la fiducia: non tutti la danno)."""
        buf = ctypes.create_string_buffer(_DIM_BUTTON_CAPS * 8)
        n = wintypes.USHORT(8)
        return (hid.HidP_GetSpecificButtonCaps(_HIDP_INPUT, _PAGINA_DIGITALIZZATORE, lc, uso, buf, ctypes.byref(n),
                                               self._pp) == _HIDP_OK and n.value > 0)

    def _valore(self, pagina: int, lc: int, uso: int, rapporto, n: int) -> int | None:
        v = wintypes.ULONG()
        if hid.HidP_GetUsageValue(_HIDP_INPUT, pagina, lc, uso, ctypes.byref(v), self._pp, rapporto, n) != _HIDP_OK:
            return None
        return v.value

    def leggi(self, rapporto, n: int) -> tuple[int | None, list[Contatto]] | None:
        """(conteggio, contatti) di un rapporto, o None se il rapporto non è di dita (altro ID)."""
        conteggio = None
        if self.conteggio is not None:
            conteggio = self._valore(_PAGINA_DIGITALIZZATORE, self.conteggio, _CONTEGGIO, rapporto, n)
            if conteggio is None:
                return None
        contatti = []
        for lc, limiti, con_fiducia in self.dita:
            x = self._valore(_PAGINA_GENERICA, lc, _X, rapporto, n)
            y = self._valore(_PAGINA_GENERICA, lc, _Y, rapporto, n)
            i = self._valore(_PAGINA_DIGITALIZZATORE, lc, _ID_CONTATTO, rapporto, n)
            if x is None or y is None or i is None:
                continue
            usi = (wintypes.USHORT * 16)()
            quanti = wintypes.ULONG(16)
            ok = hid.HidP_GetUsages(_HIDP_INPUT, _PAGINA_DIGITALIZZATORE, lc, usi, ctypes.byref(quanti), self._pp,
                                    rapporto, n) == _HIDP_OK
            accesi = usi[:quanti.value] if ok else []
            contatti.append(Contatto(i, _PUNTA in accesi, x, y, limiti, not con_fiducia or _FIDUCIA in accesi))
        if conteggio is None and not contatti:
            return None
        return conteggio, contatti


# --- il thread: finestra solo-messaggi, Raw Input e hook del mouse ---------------------------

class Touchpad:
    """su_dita(dita, t): un quadro di dita (t: time.perf_counter), {} quando nessun dito tocca.
    su_caduta(): il thread è finito da sé (errore); i gesti di Windows sono già stati rimessi.
    Tutte e due chiamate dal thread del touchpad: devono solo mettere in coda."""

    def __init__(self, su_dita: Callable[[Dita, float], None], su_caduta: Callable[[], None] | None = None):
        self.su_dita, self.su_caduta = su_dita, su_caduta
        self.attivo = False             # letto dal hook del mouse: vero = tutto fermo
        self._salvati: dict | None = None
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._thread_topo: threading.Thread | None = None  # il thread del hook del mouse
        self._topo_via = threading.Event()                 # il thread del hook deve finire
        self._pronto = threading.Event()
        self._errore: str | None = None
        self._fermo = False             # spegni() chiamato: la fine del thread non è una caduta
        self._dispositivi: dict[int, _Dispositivo | None] = {}
        self._proc = HOOKPROC(self._topo)  # tenuto in vita: Windows lo richiama

    def accendi(self) -> None:
        """Spegne i gesti di Windows, poi Raw Input e il hook. OSError se qualcosa non parte: in quel
        caso è già tutto com'era prima."""
        if self.attivo:
            return
        self._salvati = _spegni_gesti()
        self._fermo, self._errore = False, None
        self._pronto.clear()
        self._thread = threading.Thread(target=self._gira, name="touchpad", daemon=True)
        self._thread.start()
        if not self._pronto.wait(_ATTESA) or self._errore:
            errore = self._errore or "il thread del touchpad non risponde"
            self.spegni()
            raise OSError(errore)
        log.info("Modalità touchpad accesa")

    def spegni(self) -> None:
        """Toglie hook e Raw Input e rimette i gesti di Windows. Si può chiamare più volte, da ogni thread."""
        self.attivo = False
        self._fermo = True
        th, self._thread = self._thread, None
        if th is not None and th.is_alive():
            user32.PostThreadMessageW(th.native_id, _WM_QUIT, 0, 0)
            if th is not threading.current_thread():
                th.join(2)
        self._ferma_topo()  # di solito l'ha già fermato il thread del touchpad; se è bloccato, qui
        self._rimetti()

    def _rimetti(self) -> None:
        with self._lock:
            salvati, self._salvati = self._salvati, None
        if salvati is not None:
            _rimetti(salvati)

    def _topo(self, code: int, wparam: int, lparam: int) -> int:
        # Ogni movimento del mouse passa di qui: niente log, niente lavoro, solo il flag. I clic mandati da
        # un programma passano (Grillo stesso clicca: revisione.clicca, screen.py): flags di MSLLHOOKSTRUCT, a +12.
        if code == 0 and self.attivo and not ctypes.c_uint32.from_address(lparam + 12).value & _LLMHF_INJECTED:
            return 1
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _gira_topo(self, pronto: threading.Event, via: threading.Event, touchpad_tid: int) -> None:
        """Il thread del hook del mouse: solo GetMessage, così Windows lo trova sempre pronto a rispondere."""
        hook = None
        try:
            user32.PeekMessageW(ctypes.byref(wintypes.MSG()), None, 0, 0, 0)  # la coda, prima del WM_QUIT
            hook = user32.SetWindowsHookExW(_WH_MOUSE_LL, self._proc, kernel32.GetModuleHandleW(None), 0)
            if not hook:
                self._errore = f"hook del mouse non installato (errore {ctypes.get_last_error()})"
                return
            if via.is_set():
                return  # fermato mentre si installava (un WM_QUIT può essersi perso)
            pronto.set()
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        except Exception:
            log.exception("Errore nel thread del hook del mouse")
        finally:
            self.attivo = False
            if hook:
                user32.UnhookWindowsHookEx(hook)
            pronto.set()
            if not via.is_set():
                # Finito da sé: anche il thread del touchpad si ferma, e la caduta la dice lui.
                user32.PostThreadMessageW(touchpad_tid, _WM_QUIT, 0, 0)

    def _ferma_topo(self) -> None:
        """Toglie il hook del mouse e aspetta il suo thread. Si può chiamare più volte, da ogni thread."""
        th, self._thread_topo = self._thread_topo, None
        if th is None:
            return
        self._topo_via.set()
        if th.is_alive():
            user32.PostThreadMessageW(th.native_id, _WM_QUIT, 0, 0)
            if th is not threading.current_thread():
                th.join(2)

    def _gira(self) -> None:
        hwnd = None
        registrato = partito = False
        try:
            # La coda dei messaggi del thread, subito: il WM_QUIT di spegni() non deve perdersi.
            user32.PeekMessageW(ctypes.byref(wintypes.MSG()), None, 0, 0, 0)
            hmod = kernel32.GetModuleHandleW(None)
            hwnd = user32.CreateWindowExW(0, "STATIC", "Grillo touchpad", 0, 0, 0, 0, 0,
                                          ctypes.c_void_p(_HWND_MESSAGE), None, hmod, None)
            if not hwnd:
                self._errore = f"finestra non creata (errore {ctypes.get_last_error()})"
                return
            dev = (_RAWINPUTDEVICE * 1)(_RAWINPUTDEVICE(_PAGINA_DIGITALIZZATORE, _TOUCHPAD, _RIDEV_INPUTSINK, hwnd))
            if not user32.RegisterRawInputDevices(dev, 1, ctypes.sizeof(_RAWINPUTDEVICE)):
                self._errore = f"Raw Input non registrato (errore {ctypes.get_last_error()})"
                return
            registrato = True
            pronto_topo, self._topo_via = threading.Event(), threading.Event()
            self._thread_topo = threading.Thread(target=self._gira_topo, name="touchpad-mouse", daemon=True,
                                                 args=(pronto_topo, self._topo_via, threading.get_native_id()))
            self._thread_topo.start()
            if not pronto_topo.wait(_ATTESA):
                self._errore = "il hook del mouse non risponde"
                return
            if self._errore:
                return
            if self._fermo:
                return  # accendi() ha smesso di aspettare e ha già spento: il mouse non va fermato
            partito = self.attivo = True
            self._pronto.set()
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == _WM_INPUT:
                    self._input(msg.lParam)
                user32.DispatchMessageW(ctypes.byref(msg))  # WM_INPUT vuole DefWindowProc per liberare i dati
        except Exception:
            log.exception("Errore nel thread del touchpad")
            self._errore = self._errore or "errore nel thread del touchpad"
        finally:
            self.attivo = False
            self._ferma_topo()
            if registrato:
                via = (_RAWINPUTDEVICE * 1)(_RAWINPUTDEVICE(_PAGINA_DIGITALIZZATORE, _TOUCHPAD, _RIDEV_REMOVE, None))
                user32.RegisterRawInputDevices(via, 1, ctypes.sizeof(_RAWINPUTDEVICE))
            if hwnd:
                user32.DestroyWindow(hwnd)
            self._pronto.set()
            if partito and not self._fermo:
                log.error("Il thread del touchpad si è fermato da sé: touchpad normale")
                self._rimetti()
                if self.su_caduta:
                    self.su_caduta()

    def _input(self, h) -> None:
        """Un WM_INPUT: i rapporti del touchpad -> quadri di dita."""
        try:
            n = wintypes.UINT(0)
            dim = ctypes.sizeof(_RAWINPUTHEADER)
            user32.GetRawInputData(h, _RID_INPUT, None, ctypes.byref(n), dim)
            buf = ctypes.create_string_buffer(n.value)
            if not n.value or user32.GetRawInputData(h, _RID_INPUT, buf, ctypes.byref(n), dim) in (0, 0xFFFFFFFF):
                return
            testa = _RAWINPUTHEADER.from_buffer(buf)
            if testa.dwType != _RIM_TYPEHID:
                return
            d = self._dispositivo(testa.hDevice or 0)
            if d is None:
                return
            # RAWHID: dimensione di un rapporto, quanti rapporti, poi i rapporti uno dopo l'altro.
            dim_hid, quanti = (wintypes.DWORD * 2).from_buffer(buf, dim)
            t = time.perf_counter()
            for k in range(quanti):
                rapporto = ctypes.addressof(buf) + dim + 8 + k * dim_hid
                letto = d.leggi(rapporto, dim_hid)
                if letto is None:
                    continue
                dita = d.montaggio.rapporto(*letto)
                if dita is not None:
                    self.su_dita(dict(dita), t)
        except Exception:
            log.exception("Rapporto del touchpad non decodificato")

    def _dispositivo(self, h: int) -> _Dispositivo | None:
        if h not in self._dispositivi:
            try:
                self._dispositivi[h] = _Dispositivo(h)
            except OSError:
                log.exception("Touchpad %#x non usabile", h)
                self._dispositivi[h] = None  # una volta sola: non si riprova a ogni rapporto
        return self._dispositivi[h]
