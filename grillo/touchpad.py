# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""La modalità touchpad: le dita sul touchpad di precisione diventano gesti del rotore (gestures.py).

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

from .gestures import Fingers
from .i18n import _

log = logging.getLogger("grillo.touchpad")

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
hid = ctypes.WinDLL("hid")


_SPI_GET, _SPI_SET = 0x00AE, 0x00AF            # SPI_GETTOUCHPADPARAMETERS, SPI_SETTOUCHPADPARAMETERS
_SPIF_SENDCHANGE = 0x02                       # senza SPIF_UPDATEINIFILE: il profilo dell'utente non si tocca
# I gesti di Windows spenti durante la modalità (nomi dei campi di TOUCHPAD_PARAMETERS).
WINDOWS_GESTURES = ("tapEnabled", "tapAndDragEnabled", "twoFingerTapEnabled", "panEnabled", "zoomEnabled")

_WH_MOUSE_LL = 14
_WM_INPUT, _WM_QUIT = 0x00FF, 0x0012
_RIDEV_REMOVE, _RIDEV_INPUTSINK = 0x00000001, 0x00000100
_RID_INPUT, _RIDI_PREPARSEDDATA, _RIM_TYPEHID = 0x10000003, 0x20000005, 2
_HWND_MESSAGE = -3
_HIDP_INPUT, _HIDP_OK = 0, 0x00110000
_DIGITIZER_PAGE, _GENERIC_PAGE = 0x0D, 0x01
_TOUCHPAD, _X, _Y, _TIP, _CONFIDENCE, _CONTACT_ID, _COUNT = 0x05, 0x30, 0x31, 0x42, 0x47, 0x51, 0x54
_LLMHF_INJECTED = 0x01                        # nell'hook del mouse: evento mandato da un programma (anche da Grillo)
_WAIT = 5.0                                 # secondi che accendi() aspetta il thread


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


def _read_parameters() -> TOUCHPAD_PARAMETERS | None:
    p = TOUCHPAD_PARAMETERS()
    p.versionNumber = 1
    if not user32.SystemParametersInfoW(_SPI_GET, ctypes.sizeof(p), ctypes.byref(p), 0):
        return None
    return p


def _write_parameters(p: TOUCHPAD_PARAMETERS) -> bool:
    return bool(user32.SystemParametersInfoW(_SPI_SET, ctypes.sizeof(p), ctypes.byref(p), _SPIF_SENDCHANGE))


def _turn_off_gestures() -> dict[str, bool]:
    """Salva com'erano i gesti di Windows (anche nel file), poi li spegne. OSError se non si può:
    in quel caso non è cambiato niente."""
    if _file().exists():
        # Un ripristino rimasto indietro: va fatto prima, altrimenti si salverebbero i gesti già spenti al posto
        # di quelli veri. Se non riesce, il file (con i valori veri) resta e la modalità non parte.
        reset_if_needed()
        if _file().exists():
            raise OSError("Gesti del touchpad di una volta precedente non rimessi")
    p = _read_parameters()
    if p is None:
        raise OSError("Impostazioni del touchpad non lette")
    saved = {n: bool(getattr(p, n)) for n in WINDOWS_GESTURES}
    _file().parent.mkdir(parents=True, exist_ok=True)
    _file().write_text(json.dumps(saved), encoding="utf-8")  # prima di cambiarli: se si cade dopo, si rimettono
    for n in WINDOWS_GESTURES:
        setattr(p, n, 0)
    if not _write_parameters(p):
        _file().unlink(missing_ok=True)
        raise OSError("Impostazioni del touchpad non cambiate")
    return saved


def _restore(saved: dict) -> bool:
    """Rimette i gesti com'erano e toglie il file. Solo quei campi: il resto può averlo cambiato l'utente.
    Se Windows non risponde il file resta, e ci si riprova al prossimo avvio."""
    p = _read_parameters()
    if p is None:
        log.error("Touchpad gestures not restored: settings could not be read")
        return False
    for n in WINDOWS_GESTURES:
        if n in saved:
            setattr(p, n, int(bool(saved[n])))
    if not _write_parameters(p):
        log.error("Touchpad gestures not restored")
        return False
    _file().unlink(missing_ok=True)
    log.info("Touchpad gestures restored")
    return True


def reset_if_needed() -> bool:
    """All'avvio del lettore: se Grillo è caduto in modalità touchpad, rimette i gesti di Windows."""
    f = _file()
    if not f.exists():
        return False
    try:
        saved = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(saved, dict):
            raise ValueError("non è un dizionario")
    except (OSError, ValueError):
        log.exception("Touchpad restore file is damaged: removing it")
        f.unlink(missing_ok=True)
        return False
    return _restore(saved)


def available() -> str | None:
    """None se la modalità touchpad si può usare, altrimenti la frase che dice perché no."""
    if sys.getwindowsversion().build < 22000:
        return _("Touchpad mode needs Windows 11")
    p = _read_parameters()
    if p is None or not p.touchpadPresent:
        return _("No precision touchpad: use the rotor from the keyboard")
    return None


# --- dai valori di un rapporto alle dita (senza Windows) ------------------------------------

@dataclass
class Contact:
    """I valori di una collezione-dito di un rapporto, e i limiti logici di X e Y (min x, max x, min y, max y).
    fiducia falsa: il touchpad dice che non è un dito (il palmo appoggiato); chi non la dà vale sempre vera."""
    id: int
    points_to: bool
    x: int
    y: int
    limits: tuple[int, int, int, int]
    confidence: bool = True


def _normalize(v: int, minimum: int, maximum: int) -> float:
    if maximum <= minimum:
        return 0.0
    return min(1.0, max(0.0, (v - minimum) / (maximum - minimum)))


class Assembly:
    """Mette insieme i rapporti in quadri. Il primo rapporto di un quadro porta il conteggio dei
    contatti; se sono più delle collezioni-dito del rapporto, i successivi hanno conteggio 0 e
    portano il resto (modo ibrido). Le collezioni oltre il conteggio non valgono."""

    def __init__(self):
        self._expected = 0
        self._seen = 0
        self._fingers: Fingers = {}

    def report(self, count: int | None, contacts: list[Contact]) -> Fingers | None:
        """Le dita del quadro, quando è completo; None se aspetta altri rapporti (o se il rapporto
        è una continuazione senza inizio). conteggio None: il dispositivo non lo dà, ogni rapporto
        è un quadro intero."""
        if count is None:
            self._expected = 0
            return self._fingers_of(contacts)
        if count > 0:
            self._expected, self._seen, self._fingers = count, 0, {}
        elif not self._expected:
            return None
        amount = min(len(contacts), self._expected - self._seen)
        self._fingers.update(self._fingers_of(contacts[:amount]))
        self._seen += amount
        if self._seen < self._expected:
            return None
        self._expected = 0
        return self._fingers

    @staticmethod
    def _fingers_of(contacts: list[Contact]) -> Fingers:
        return {c.id: (_normalize(c.x, c.limits[0], c.limits[1]), _normalize(c.y, c.limits[2], c.limits[3]))
                for c in contacts if c.points_to and c.confidence}


# --- dai rapporti HID ai valori (hid.dll) ----------------------------------------------------

def _covers(c: HIDP_VALUE_CAPS, page: int, use: int) -> bool:
    if c.UsagePage != page:
        return False
    return c.UsageMin <= use <= c.UsageMax if c.IsRange else c.UsageMin == use


class _Device:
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
        amount = wintypes.USHORT(caps.NumberInputValueCaps)
        values = (HIDP_VALUE_CAPS * max(1, amount.value))()
        if hid.HidP_GetValueCaps(_HIDP_INPUT, values, ctypes.byref(amount), self._pp) != _HIDP_OK:
            raise OSError("HidP_GetValueCaps non riuscita")
        values = values[:amount.value]
        self.count = next((c.LinkCollection for c in values if _covers(c, _DIGITIZER_PAGE, _COUNT)),
                              None)
        # Le collezioni-dito: quelle che hanno una X. Nell'ordine del rapporto. (lc, limiti, dà la fiducia)
        self.fingers: list[tuple[int, tuple[int, int, int, int], bool]] = []
        for lc in sorted({c.LinkCollection for c in values if _covers(c, _GENERIC_PAGE, _X)}):
            x = next(c for c in values if c.LinkCollection == lc and _covers(c, _GENERIC_PAGE, _X))
            y = next((c for c in values if c.LinkCollection == lc and _covers(c, _GENERIC_PAGE, _Y)), None)
            if y is not None:
                self.fingers.append((lc, (x.LogicalMin, x.LogicalMax, y.LogicalMin, y.LogicalMax), self._ha(lc, _CONFIDENCE)))
        if not self.fingers:
            raise OSError("Nessuna collezione-dito nel touchpad")
        for lc, (x0, x1, y0, y1), with_confidence in self.fingers:  # per la prova dal vivo: un touchpad nuovo, una volta
            log.info("Touchpad %#x, finger collection %d: x from %d to %d, y from %d to %d%s", h, lc, x0, x1, y0, y1,
                     ", with confidence" if with_confidence else "")
        self.assembly = Assembly()

    def _ha(self, lc: int, use: int) -> bool:
        """La collezione ha questo pulsante del digitalizzatore (per la fiducia: non tutti la danno)."""
        buf = ctypes.create_string_buffer(_DIM_BUTTON_CAPS * 8)
        n = wintypes.USHORT(8)
        return (hid.HidP_GetSpecificButtonCaps(_HIDP_INPUT, _DIGITIZER_PAGE, lc, use, buf, ctypes.byref(n),
                                               self._pp) == _HIDP_OK and n.value > 0)

    def _value(self, page: int, lc: int, use: int, report, n: int) -> int | None:
        v = wintypes.ULONG()
        if hid.HidP_GetUsageValue(_HIDP_INPUT, page, lc, use, ctypes.byref(v), self._pp, report, n) != _HIDP_OK:
            return None
        return v.value

    def read(self, report, n: int) -> tuple[int | None, list[Contact]] | None:
        """(conteggio, contatti) di un rapporto, o None se il rapporto non è di dita (altro ID)."""
        count = None
        if self.count is not None:
            count = self._value(_DIGITIZER_PAGE, self.count, _COUNT, report, n)
            if count is None:
                return None
        contacts = []
        for lc, limits, with_confidence in self.fingers:
            x = self._value(_GENERIC_PAGE, lc, _X, report, n)
            y = self._value(_GENERIC_PAGE, lc, _Y, report, n)
            i = self._value(_DIGITIZER_PAGE, lc, _CONTACT_ID, report, n)
            if x is None or y is None or i is None:
                continue
            uses = (wintypes.USHORT * 16)()
            amount = wintypes.ULONG(16)
            ok = hid.HidP_GetUsages(_HIDP_INPUT, _DIGITIZER_PAGE, lc, uses, ctypes.byref(amount), self._pp,
                                    report, n) == _HIDP_OK
            turned_on = uses[:amount.value] if ok else []
            contacts.append(Contact(i, _TIP in turned_on, x, y, limits, not with_confidence or _CONFIDENCE in turned_on))
        if count is None and not contacts:
            return None
        return count, contacts


# --- il thread: finestra solo-messaggi, Raw Input e hook del mouse ---------------------------

class Touchpad:
    """su_dita(dita, t): un quadro di dita (t: time.perf_counter), {} quando nessun dito tocca.
    su_caduta(): il thread è finito da sé (errore); i gesti di Windows sono già stati rimessi.
    Tutte e due chiamate dal thread del touchpad: devono solo mettere in coda."""

    def __init__(self, on_fingers: Callable[[Fingers, float], None], on_crash: Callable[[], None] | None = None):
        self.on_fingers, self.on_crash = on_fingers, on_crash
        self.active = False             # letto dal hook del mouse: vero = tutto fermo
        self._saved: dict | None = None
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._mouse_thread: threading.Thread | None = None  # il thread del hook del mouse
        self._mouse_quit = threading.Event()                 # il thread del hook deve finire
        self._ready_event = threading.Event()
        self._error: str | None = None
        self._stopped = False             # spegni() chiamato: la fine del thread non è una caduta
        self._devices: dict[int, _Device | None] = {}
        self._proc = HOOKPROC(self._mouse_hook)  # tenuto in vita: Windows lo richiama

    def turn_on(self) -> None:
        """Spegne i gesti di Windows, poi Raw Input e il hook. OSError se qualcosa non parte: in quel
        caso è già tutto com'era prima."""
        if self.active:
            return
        self._saved = _turn_off_gestures()
        self._stopped, self._error = False, None
        self._ready_event.clear()
        self._thread = threading.Thread(target=self._run, name="touchpad", daemon=True)
        self._thread.start()
        if not self._ready_event.wait(_WAIT) or self._error:
            error = self._error or "il thread del touchpad non risponde"
            self.turn_off()
            raise OSError(error)
        log.info("Touchpad mode on")

    def turn_off(self) -> None:
        """Toglie hook e Raw Input e rimette i gesti di Windows. Si può chiamare più volte, da ogni thread."""
        self.active = False
        self._stopped = True
        th, self._thread = self._thread, None
        if th is not None and th.is_alive():
            user32.PostThreadMessageW(th.native_id, _WM_QUIT, 0, 0)
            if th is not threading.current_thread():
                th.join(2)
        self._stop_mouse()  # di solito l'ha già fermato il thread del touchpad; se è bloccato, qui
        self._restore()

    def _restore(self) -> None:
        with self._lock:
            saved, self._saved = self._saved, None
        if saved is not None:
            _restore(saved)

    def _mouse_hook(self, code: int, wparam: int, lparam: int) -> int:
        # Ogni movimento del mouse passa di qui: niente log, niente lavoro, solo il flag. I clic mandati da
        # un programma passano (Grillo stesso clicca: revisione.clicca, screen.py): flags di MSLLHOOKSTRUCT, a +12.
        if code == 0 and self.active and not ctypes.c_uint32.from_address(lparam + 12).value & _LLMHF_INJECTED:
            return 1
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _run_mouse(self, ready_flag: threading.Event, go: threading.Event, touchpad_tid: int) -> None:
        """Il thread del hook del mouse: solo GetMessage, così Windows lo trova sempre pronto a rispondere."""
        hook = None
        try:
            user32.PeekMessageW(ctypes.byref(wintypes.MSG()), None, 0, 0, 0)  # la coda, prima del WM_QUIT
            hook = user32.SetWindowsHookExW(_WH_MOUSE_LL, self._proc, kernel32.GetModuleHandleW(None), 0)
            if not hook:
                self._error = f"hook del mouse non installato (errore {ctypes.get_last_error()})"
                return
            if go.is_set():
                return  # fermato mentre si installava (un WM_QUIT può essersi perso)
            ready_flag.set()
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        except Exception:
            log.exception("Error in the mouse hook thread")
        finally:
            self.active = False
            if hook:
                user32.UnhookWindowsHookEx(hook)
            ready_flag.set()
            if not go.is_set():
                # Finito da sé: anche il thread del touchpad si ferma, e la caduta la dice lui.
                user32.PostThreadMessageW(touchpad_tid, _WM_QUIT, 0, 0)

    def _stop_mouse(self) -> None:
        """Toglie il hook del mouse e aspetta il suo thread. Si può chiamare più volte, da ogni thread."""
        th, self._mouse_thread = self._mouse_thread, None
        if th is None:
            return
        self._mouse_quit.set()
        if th.is_alive():
            user32.PostThreadMessageW(th.native_id, _WM_QUIT, 0, 0)
            if th is not threading.current_thread():
                th.join(2)

    def _run(self) -> None:
        hwnd = None
        registered = started = False
        try:
            # La coda dei messaggi del thread, subito: il WM_QUIT di spegni() non deve perdersi.
            user32.PeekMessageW(ctypes.byref(wintypes.MSG()), None, 0, 0, 0)
            hmod = kernel32.GetModuleHandleW(None)
            hwnd = user32.CreateWindowExW(0, "STATIC", "Grillo touchpad", 0, 0, 0, 0, 0,
                                          ctypes.c_void_p(_HWND_MESSAGE), None, hmod, None)
            if not hwnd:
                self._error = f"finestra non creata (errore {ctypes.get_last_error()})"
                return
            dev = (_RAWINPUTDEVICE * 1)(_RAWINPUTDEVICE(_DIGITIZER_PAGE, _TOUCHPAD, _RIDEV_INPUTSINK, hwnd))
            if not user32.RegisterRawInputDevices(dev, 1, ctypes.sizeof(_RAWINPUTDEVICE)):
                self._error = f"Raw Input non registrato (errore {ctypes.get_last_error()})"
                return
            registered = True
            mouse_ready, self._mouse_quit = threading.Event(), threading.Event()
            self._mouse_thread = threading.Thread(target=self._run_mouse, name="touchpad-mouse", daemon=True,
                                                 args=(mouse_ready, self._mouse_quit, threading.get_native_id()))
            self._mouse_thread.start()
            if not mouse_ready.wait(_WAIT):
                self._error = "il hook del mouse non risponde"
                return
            if self._error:
                return
            if self._stopped:
                return  # accendi() ha smesso di aspettare e ha già spento: il mouse non va fermato
            started = self.active = True
            self._ready_event.set()
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == _WM_INPUT:
                    self._input(msg.lParam)
                user32.DispatchMessageW(ctypes.byref(msg))  # WM_INPUT vuole DefWindowProc per liberare i dati
        except Exception:
            log.exception("Error in the touchpad thread")
            self._error = self._error or "errore nel thread del touchpad"
        finally:
            self.active = False
            self._stop_mouse()
            if registered:
                go = (_RAWINPUTDEVICE * 1)(_RAWINPUTDEVICE(_DIGITIZER_PAGE, _TOUCHPAD, _RIDEV_REMOVE, None))
                user32.RegisterRawInputDevices(go, 1, ctypes.sizeof(_RAWINPUTDEVICE))
            if hwnd:
                user32.DestroyWindow(hwnd)
            self._ready_event.set()
            if started and not self._stopped:
                log.error("The touchpad thread stopped by itself: back to the normal touchpad")
                self._restore()
                if self.on_crash:
                    self.on_crash()

    def _input(self, h) -> None:
        """Un WM_INPUT: i rapporti del touchpad -> quadri di dita."""
        try:
            n = wintypes.UINT(0)
            dim = ctypes.sizeof(_RAWINPUTHEADER)
            user32.GetRawInputData(h, _RID_INPUT, None, ctypes.byref(n), dim)
            buf = ctypes.create_string_buffer(n.value)
            if not n.value or user32.GetRawInputData(h, _RID_INPUT, buf, ctypes.byref(n), dim) in (0, 0xFFFFFFFF):
                return
            head = _RAWINPUTHEADER.from_buffer(buf)
            if head.dwType != _RIM_TYPEHID:
                return
            d = self._device(head.hDevice or 0)
            if d is None:
                return
            # RAWHID: dimensione di un rapporto, quanti rapporti, poi i rapporti uno dopo l'altro.
            dim_hid, amount = (wintypes.DWORD * 2).from_buffer(buf, dim)
            t = time.perf_counter()
            for k in range(amount):
                report = ctypes.addressof(buf) + dim + 8 + k * dim_hid
                read_value = d.read(report, dim_hid)
                if read_value is None:
                    continue
                fingers = d.assembly.report(*read_value)
                if fingers is not None:
                    self.on_fingers(dict(fingers), t)
        except Exception:
            log.exception("Touchpad report could not be decoded")

    def _device(self, h: int) -> _Device | None:
        if h not in self._devices:
            try:
                self._devices[h] = _Device(h)
            except OSError:
                log.exception("Touchpad %#x is not usable", h)
                self._devices[h] = None  # una volta sola: non si riprova a ogni rapporto
        return self._devices[h]
