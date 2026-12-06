# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Le barre braille dello standard HID (pagina di utilizzo 0x41): trovarle, scriverci, leggerne i tasti.

Lo standard è del 2018 (Microsoft, Apple, Google e i produttori): Orbit Reader, Mantis Q40, Focus 40,
Brailliant in modalità OpenBraille e altre. Non serve nessun driver del produttore: Windows le vede come
qualunque dispositivo HID e hid.dll fa il resto. Il modello è il driver di NVDA (hidBrailleStandard.py,
GPL-2.0-or-later), riscritto qui.

Tre thread, nessuno è quello del lettore:
- `Cercatore`: ogni pochi secondi, se non c'è una barra, cerca tra i dispositivi HID quello con la
  pagina 0x41 e lo apre. Se la barra si stacca, torna a cercare. Così una barra attaccata dopo, o
  riattaccata, si collega da sola.
- scrittura (`Barra._scrivi`): tiene solo l'ultima riga chiesta (le vecchie non servono più) e fa
  lampeggiare il cursore (punti 7 e 8).
- lettura (`Barra._leggi`): i rapporti dei tasti. Un gesto parte quando si lascia il primo tasto di una
  combinazione, come in NVDA: due tasti insieme sono un gesto solo.

Quello che serve al lettore gli arriva con `manda` (la coda del lettore): ("barra", Barra | None),
("barra_tasti", Gesto, istante), ("barra_avviso", testo).

Diagnostica: tutto va nel logger «grillo.barra», che il nucleo scrive anche in logs/braille.log (vedi
__main__.py): dispositivi trovati, descrittore (celle, tasti), rapporti dei tasti non riconosciuti.
"""

import ctypes
import dataclasses
import logging
import sys
import threading
import time
from ctypes import wintypes
from typing import Callable

from .i18n import _

log = logging.getLogger("grillo.barra")

PAGE = 0x41
LINE, CELL_8, CELL_6, CELL_COUNT = 0x02, 0x03, 0x04, 0x05
ROUTING_1, ROUTING_2, ROUTING_3 = 0xFA, 0xFB, 0xFC
ROUTING_KEY = 0x100
CURSOR = 0xC0                # punti 7 e 8
BLINK = 0.5               # secondi tra acceso e spento
EVERY = 3.0                    # secondi tra una ricerca e l'altra

# I nomi dei tasti dello standard (pagina 0x41), come li chiama Grillo.
NAMES = {0x201: "punto1", 0x202: "punto2", 0x203: "punto3", 0x204: "punto4", 0x205: "punto5", 0x206: "punto6",
        0x207: "punto7", 0x208: "punto8", 0x209: "spazio", 0x20A: "spazio_sinistro", 0x20B: "spazio_destro",
        0x210: "joystick_centro", 0x211: "joystick_su", 0x212: "joystick_giu", 0x213: "joystick_sinistra",
        0x214: "joystick_destra", 0x215: "dpad_centro", 0x216: "dpad_su", 0x217: "dpad_giu",
        0x218: "dpad_sinistra", 0x219: "dpad_destra", 0x21A: "indietro", 0x21B: "avanti",
        0x21C: "bilanciere_su", 0x21D: "bilanciere_giu", 0x21E: "bilanciere_premuto"}


@dataclasses.dataclass(frozen=True)
class Gesture:
    """Una combinazione di tasti della barra: i nomi (NOMI, o «pagina:uso» per quelli fuori standard) e le
    celle dei tasti di instradamento premuti."""
    keys: frozenset[str]
    cells: tuple[int, ...] = ()

    def __str__(self) -> str:
        names = sorted(self.keys) + [f"instrada{c + 1}" for c in self.cells]
        return "+".join(names) or "none"


@dataclasses.dataclass(frozen=True)
class Button:
    """Che cosa vuol dire un indice di dati (DataIndex) di un rapporto: il tasto o la cella."""
    name: str | None
    cell: int | None = None


def buttons(caps: list[dict]) -> dict[int, Button]:
    """Dai pulsanti del descrittore (HIDP_BUTTON_CAPS, come dizionari: pagina, uso_min, uso_max, indice_min,
    indice_max, collezione, uso_collezione) a DataIndex -> Pulsante.

    Windows dà le capacità in ordine inverso, e i tasti di instradamento a volte come un intervallo di usi
    (bit da 1 che Windows unisce): qualunque cosa sta in una collezione «Router Set 1» è un tasto di
    instradamento (lezione di NVDA, PR 18248). La cella si conta di seguito in tutte le collezioni «Router Set 1»:
    su una barra a più righe con una collezione per riga, la prima cella della seconda riga viene dopo l'ultima
    della prima, come le celle che si scrivono (per_rapporto). Gli altri insiemi di instradamento (2 e 3) per ora
    si nominano e basta."""
    out: dict[int, Button] = {}
    seen_cells = 0
    for c in reversed(caps):
        n = c["indice_max"] - c["indice_min"] + 1
        for k in range(n):
            index = c["indice_min"] + k
            use = c["uso_min"] + k if c["uso_max"] > c["uso_min"] else c["uso_min"]
            if c.get("uso_collezione") == ROUTING_1 and c.get("pagina_collezione", PAGE) == PAGE:
                out[index] = Button(None, seen_cells)
                seen_cells += 1
            elif c["pagina"] == PAGE and use in NAMES:
                out[index] = Button(NAMES[use])
            elif c["pagina"] == PAGE and c.get("uso_collezione") in (ROUTING_2, ROUTING_3):
                out[index] = Button(f"instradamento{c['uso_collezione'] - ROUTING_1 + 1}_{k}")
            else:
                out[index] = Button(f"{c['pagina']:X}:{use:X}")
    return out


def per_report(lines: list[tuple[int, int, int, int]], cells: list[int]) -> list[tuple[int, list]]:
    """Le celle di tutta la barra (una riga dopo l'altra) divise per rapporto d'uscita. righe: per ogni riga del
    descrittore (numero del rapporto, collezione, uso, quante celle), nell'ordine delle righe. Restituisce
    [(numero del rapporto, [(collezione, uso, celle della riga), ...]), ...]: le righe che stanno nello stesso
    rapporto si scrivono insieme (come in NVDA), le altre in rapporti a parte."""
    out: list[tuple[int, list]] = []
    since = 0
    for rid, collection, use, n in lines:
        chunk = list(cells[since:since + n]) + [0] * max(0, since + n - len(cells))
        since += n
        if out and out[-1][0] == rid:
            out[-1][1].append((collection, use, chunk))
        else:
            out.append((rid, [(collection, use, chunk)]))
    return out


class Chords:
    """Dai tasti premuti in ogni rapporto ai gesti: si manda la combinazione quando il numero di tasti
    giù cala, poi si ignorano gli altri rilasci della stessa combinazione (come in NVDA)."""

    def __init__(self):
        self._down: frozenset[int] = frozenset()
        self._ignore = False

    def report(self, down: frozenset[int], meaning: dict[int, Button]) -> Gesture | None:
        gesture = None
        if len(down) > len(self._down):
            self._ignore = False
        elif len(down) < len(self._down) and not self._ignore:
            keys = [meaning[i] for i in self._down if i in meaning]
            gesture = Gesture(frozenset(p.name for p in keys if p.name),
                          tuple(sorted(p.cell for p in keys if p.cell is not None)))
            self._ignore = True
        self._down = down
        return gesture


def with_cursor(cells: list[int], cursor: int | None, on: bool) -> list[int]:
    if cursor is None or not on or not 0 <= cursor < len(cells):
        return cells
    out = list(cells)
    out[cursor] |= CURSOR
    return out


# --- Windows: hid.dll, SetupAPI, kernel32 -------------------------------------------------------

_HIDP_OK = 0x00110000
_INPUT, _OUTPUT = 0, 1
_GENERIC_READ, _GENERIC_WRITE = 0x80000000, 0x40000000
_SHARED = 0x00000001 | 0x00000002      # FILE_SHARE_READ | FILE_SHARE_WRITE
_OPEN_EXISTING = 3
_DIGCF = 0x00000002 | 0x00000010          # DIGCF_PRESENT | DIGCF_DEVICEINTERFACE
_INVALID = ctypes.c_void_p(-1).value
_ERROR_SHARING, _ERROR_ACCESS = 32, 5
_OVERLAPPED_FLAG = 0x40000000                 # FILE_FLAG_OVERLAPPED: la lettura non blocca il thread per sempre
_IN_PROGRESS, _WAIT_TIMEOUT = 997, 258     # ERROR_IO_PENDING, WAIT_TIMEOUT


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16), ("Data3", ctypes.c_uint16),
                ("Data4", ctypes.c_ubyte * 8)]


class _SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint32), ("InterfaceClassGuid", _GUID), ("Flags", ctypes.c_uint32),
                ("Reserved", ctypes.c_size_t)]


class _OVERLAPPED(ctypes.Structure):
    _fields_ = [("Internal", ctypes.c_size_t), ("InternalHigh", ctypes.c_size_t), ("Offset", ctypes.c_uint32),
                ("OffsetHigh", ctypes.c_uint32), ("hEvent", wintypes.HANDLE)]


class _HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Size", ctypes.c_uint32), ("VendorID", wintypes.USHORT), ("ProductID", wintypes.USHORT),
                ("VersionNumber", wintypes.USHORT)]


class HIDP_CAPS(ctypes.Structure):
    _fields_ = [("Usage", wintypes.USHORT), ("UsagePage", wintypes.USHORT),
                ("InputReportByteLength", wintypes.USHORT), ("OutputReportByteLength", wintypes.USHORT),
                ("FeatureReportByteLength", wintypes.USHORT), ("Reserved", wintypes.USHORT * 17),
                ("NumberLinkCollectionNodes", wintypes.USHORT), ("NumberInputButtonCaps", wintypes.USHORT),
                ("NumberInputValueCaps", wintypes.USHORT), ("NumberInputDataIndices", wintypes.USHORT),
                ("NumberOutputButtonCaps", wintypes.USHORT), ("NumberOutputValueCaps", wintypes.USHORT),
                ("NumberOutputDataIndices", wintypes.USHORT), ("NumberFeatureButtonCaps", wintypes.USHORT),
                ("NumberFeatureValueCaps", wintypes.USHORT), ("NumberFeatureDataIndices", wintypes.USHORT)]


class _Range(ctypes.Structure):
    # L'unione Range/NotRange di hidpi.h: con NotRange, UsageMin è Usage e DataIndexMin è DataIndex.
    _fields_ = [("UsageMin", wintypes.USHORT), ("UsageMax", wintypes.USHORT),
                ("StringMin", wintypes.USHORT), ("StringMax", wintypes.USHORT),
                ("DesignatorMin", wintypes.USHORT), ("DesignatorMax", wintypes.USHORT),
                ("DataIndexMin", wintypes.USHORT), ("DataIndexMax", wintypes.USHORT)]


class HIDP_BUTTON_CAPS(ctypes.Structure):
    _fields_ = [("UsagePage", wintypes.USHORT), ("ReportID", ctypes.c_ubyte), ("IsAlias", ctypes.c_ubyte),
                ("BitField", wintypes.USHORT), ("LinkCollection", wintypes.USHORT),
                ("LinkUsage", wintypes.USHORT), ("LinkUsagePage", wintypes.USHORT),
                ("IsRange", ctypes.c_ubyte), ("IsStringRange", ctypes.c_ubyte),
                ("IsDesignatorRange", ctypes.c_ubyte), ("IsAbsolute", ctypes.c_ubyte),
                ("ReportCount", wintypes.USHORT), ("Reserved2", wintypes.USHORT),
                ("Reserved", ctypes.c_uint32 * 9), ("u", _Range)]


class HIDP_VALUE_CAPS(ctypes.Structure):
    _fields_ = [("UsagePage", wintypes.USHORT), ("ReportID", ctypes.c_ubyte), ("IsAlias", ctypes.c_ubyte),
                ("BitField", wintypes.USHORT), ("LinkCollection", wintypes.USHORT),
                ("LinkUsage", wintypes.USHORT), ("LinkUsagePage", wintypes.USHORT),
                ("IsRange", ctypes.c_ubyte), ("IsStringRange", ctypes.c_ubyte),
                ("IsDesignatorRange", ctypes.c_ubyte), ("IsAbsolute", ctypes.c_ubyte),
                ("HasNull", ctypes.c_ubyte), ("Reserved", ctypes.c_ubyte),
                ("BitSize", wintypes.USHORT), ("ReportCount", wintypes.USHORT),
                ("Reserved2", wintypes.USHORT * 5), ("UnitsExp", ctypes.c_uint32), ("Units", ctypes.c_uint32),
                ("LogicalMin", ctypes.c_int32), ("LogicalMax", ctypes.c_int32),
                ("PhysicalMin", ctypes.c_int32), ("PhysicalMax", ctypes.c_int32), ("u", _Range)]


class HIDP_DATA(ctypes.Structure):
    _fields_ = [("DataIndex", wintypes.USHORT), ("Reserved", wintypes.USHORT), ("RawValue", ctypes.c_uint32)]



_dll: dict = {}


def _win():
    """hid.dll, setupapi.dll e kernel32 con i tipi degli argomenti: caricati solo quando servono."""
    if _dll:
        return _dll["hid"], _dll["setup"], _dll["k32"]
    hid = ctypes.WinDLL("hid")
    setup = ctypes.WinDLL("setupapi", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    P, H = ctypes.c_void_p, wintypes.HANDLE
    hid.HidD_GetHidGuid.argtypes = [ctypes.POINTER(_GUID)]
    hid.HidD_GetPreparsedData.argtypes = [H, ctypes.POINTER(P)]
    hid.HidD_GetPreparsedData.restype = wintypes.BOOLEAN
    hid.HidD_FreePreparsedData.argtypes = [P]
    hid.HidD_GetAttributes.argtypes = [H, ctypes.POINTER(_HIDD_ATTRIBUTES)]
    hid.HidD_GetAttributes.restype = wintypes.BOOLEAN
    for f in ("HidD_GetProductString", "HidD_GetManufacturerString"):
        getattr(hid, f).argtypes = [H, P, wintypes.ULONG]
        getattr(hid, f).restype = wintypes.BOOLEAN
    hid.HidD_SetOutputReport.argtypes = [H, P, wintypes.ULONG]
    hid.HidD_SetOutputReport.restype = wintypes.BOOLEAN
    hid.HidP_GetCaps.argtypes = [P, ctypes.POINTER(HIDP_CAPS)]
    hid.HidP_GetCaps.restype = ctypes.c_long
    hid.HidP_GetButtonCaps.argtypes = [ctypes.c_int, ctypes.POINTER(HIDP_BUTTON_CAPS),
                                       ctypes.POINTER(wintypes.USHORT), P]
    hid.HidP_GetButtonCaps.restype = ctypes.c_long
    hid.HidP_GetValueCaps.argtypes = [ctypes.c_int, ctypes.POINTER(HIDP_VALUE_CAPS),
                                      ctypes.POINTER(wintypes.USHORT), P]
    hid.HidP_GetValueCaps.restype = ctypes.c_long
    hid.HidP_MaxDataListLength.argtypes = [ctypes.c_int, P]
    hid.HidP_MaxDataListLength.restype = wintypes.ULONG
    hid.HidP_GetData.argtypes = [ctypes.c_int, ctypes.POINTER(HIDP_DATA), ctypes.POINTER(wintypes.ULONG), P,
                                 P, wintypes.ULONG]
    hid.HidP_GetData.restype = ctypes.c_long
    hid.HidP_SetUsageValueArray.argtypes = [ctypes.c_int, wintypes.USHORT, wintypes.USHORT, wintypes.USHORT, P,
                                            wintypes.USHORT, P, P, wintypes.ULONG]
    hid.HidP_SetUsageValueArray.restype = ctypes.c_long
    setup.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(_GUID), wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
    setup.SetupDiGetClassDevsW.restype = P
    setup.SetupDiEnumDeviceInterfaces.argtypes = [P, P, ctypes.POINTER(_GUID), wintypes.DWORD,
                                                  ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA)]
    setup.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOL
    setup.SetupDiGetDeviceInterfaceDetailW.argtypes = [P, ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA), P,
                                                       wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), P]
    setup.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOL
    setup.SetupDiDestroyDeviceInfoList.argtypes = [P]
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, P, wintypes.DWORD,
                                wintypes.DWORD, H]
    k32.CreateFileW.restype = H
    k32.ReadFile.argtypes = [H, P, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), P]
    k32.ReadFile.restype = wintypes.BOOL
    k32.WriteFile.argtypes = [H, P, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), P]
    k32.WriteFile.restype = wintypes.BOOL
    k32.CancelIoEx.argtypes = [H, P]
    k32.CreateEventW.argtypes = [P, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    k32.CreateEventW.restype = H
    k32.WaitForSingleObject.argtypes = [H, wintypes.DWORD]
    k32.WaitForSingleObject.restype = wintypes.DWORD
    k32.GetOverlappedResult.argtypes = [H, ctypes.POINTER(_OVERLAPPED), ctypes.POINTER(wintypes.DWORD), wintypes.BOOL]
    k32.GetOverlappedResult.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [H]
    _dll.update(hid=hid, setup=setup, k32=k32)
    return hid, setup, k32


def paths() -> list[str]:
    """I percorsi di tutti i dispositivi HID presenti."""
    hid, setup, __ = _win()
    guid = _GUID()
    hid.HidD_GetHidGuid(ctypes.byref(guid))
    h = setup.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, _DIGCF)
    if not h or h == _INVALID:
        return []
    out = []
    try:
        i = 0
        while True:
            data = _SP_DEVICE_INTERFACE_DATA(cbSize=ctypes.sizeof(_SP_DEVICE_INTERFACE_DATA))
            if not setup.SetupDiEnumDeviceInterfaces(h, None, ctypes.byref(guid), i, ctypes.byref(data)):
                break
            i += 1
            serve = wintypes.DWORD()
            setup.SetupDiGetDeviceInterfaceDetailW(h, ctypes.byref(data), None, 0, ctypes.byref(serve), None)
            if not serve.value:
                continue
            buf = ctypes.create_string_buffer(serve.value)
            # SP_DEVICE_INTERFACE_DETAIL_DATA_W: cbSize vale 8 a 64 bit, 6 a 32 (un DWORD e un WCHAR, allineati).
            ctypes.c_uint32.from_buffer(buf).value = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            if setup.SetupDiGetDeviceInterfaceDetailW(h, ctypes.byref(data), buf, serve, None, None):
                out.append(ctypes.wstring_at(ctypes.addressof(buf) + 4))
    finally:
        setup.SetupDiDestroyDeviceInfoList(h)
    return out


def _open(path: str, access: int, flag: int = 0) -> tuple[int | None, int]:
    __, __, k32 = _win()
    h = k32.CreateFileW(path, access, _SHARED, None, _OPEN_EXISTING, flag, None)
    if not h or h == _INVALID:
        return None, ctypes.get_last_error()
    return h, 0


def _string(h: int, f: str) -> str:
    hid, __, __ = _win()
    buf = ctypes.create_unicode_buffer(256)
    return buf.value.strip() if getattr(hid, f)(h, buf, ctypes.sizeof(buf)) else ""


class _Descriptor:
    """Quello che hid.dll sa di un dispositivo: capacità, celle, pulsanti."""

    def __init__(self, h: int):
        hid, __, __ = _win()
        self.pp = ctypes.c_void_p()
        if not hid.HidD_GetPreparsedData(h, ctypes.byref(self.pp)):
            raise OSError("HidD_GetPreparsedData failed")
        self.caps = HIDP_CAPS()
        if hid.HidP_GetCaps(self.pp, ctypes.byref(self.caps)) != _HIDP_OK:
            self.release()
            raise OSError("HidP_GetCaps failed")

    def braille(self) -> bool:
        return self.caps.UsagePage == PAGE

    def values(self, kind: int) -> list:
        hid, __, __ = _win()
        n = self.caps.NumberOutputValueCaps if kind == _OUTPUT else self.caps.NumberInputValueCaps
        if not n:
            return []
        arr, amount = (HIDP_VALUE_CAPS * n)(), wintypes.USHORT(n)
        if hid.HidP_GetValueCaps(kind, arr, ctypes.byref(amount), self.pp) != _HIDP_OK:
            return []
        return list(arr[:amount.value])

    def buttons(self) -> list:
        hid, __, __ = _win()
        n = self.caps.NumberInputButtonCaps
        if not n:
            return []
        arr, amount = (HIDP_BUTTON_CAPS * n)(), wintypes.USHORT(n)
        if hid.HidP_GetButtonCaps(_INPUT, arr, ctypes.byref(amount), self.pp) != _HIDP_OK:
            return []
        return list(arr[:amount.value])

    def release(self) -> None:
        if self.pp:
            _win()[0].HidD_FreePreparsedData(self.pp)
            self.pp = ctypes.c_void_p()


class Bar:
    """Una barra HID braille aperta. `celle`, `nome`, `scrivi(celle, cursore)`, `chiudi()`."""

    def __init__(self, path: str, h_write: int, h_read: int, d: _Descriptor, name: str,
                 on_gesture: Callable[[Gesture], None], on_lost: Callable[["Bar"], None],
                 blinks: bool = True):
        self.path, self.name, self._d = path, name, d
        self._hs, self._hl = h_write, h_read
        self._on_gesture, self._on_lost = on_gesture, on_lost
        self.blinks = blinks
        lines = [v for v in d.values(_OUTPUT) if v.UsagePage == PAGE and v.LinkUsage == LINE
                 and v.u.UsageMin in (CELL_8, CELL_6) and v.ReportCount > 0]
        if not lines:
            raise OSError("the display has no cell rows in its descriptor")
        # Le barre a più righe (Monarch, Dot Pad come HID): tutte le righe, se hanno le stesse celle (come NVDA);
        # il testo continua da una riga all'altra.
        equal = [r for r in lines if r.ReportCount == lines[0].ReportCount]
        if len(equal) != len(lines):
            log.warning("Righe di lunghezze diverse (%s): uso solo la prima", [r.ReportCount for r in lines])
            equal = lines[:1]
        self._lines = equal
        self.lines, self.columns = len(equal), equal[0].ReportCount
        self.cells = self.lines * self.columns
        self._meaning = buttons([{
            "pagina": b.UsagePage, "uso_min": b.u.UsageMin, "uso_max": b.u.UsageMax if b.IsRange else b.u.UsageMin,
            "indice_min": b.u.DataIndexMin, "indice_max": b.u.DataIndexMax if b.IsRange else b.u.DataIndexMin,
            "collezione": b.LinkCollection, "uso_collezione": b.LinkUsage, "pagina_collezione": b.LinkUsagePage,
        } for b in d.buttons()])
        log.info("Barra %s: %d righe da %d celle, rapporti uscita %d byte, ingresso %d byte, %d tasti noti",
                 name, self.lines, self.columns, d.caps.OutputReportByteLength, d.caps.InputReportByteLength,
                 len(self._meaning))
        log.info("Tasti della barra: %s", ", ".join(
            f"{i}={p.name or f'cella{p.cell + 1}'}" for i, p in sorted(self._meaning.items())))
        self._chords = Chords()
        self._line: tuple[list[int], int | None] | None = None
        self._new = threading.Event()
        self._closed = False
        self._alive = 2                     # i thread ancora aperti: l'ultimo che esce libera il descrittore
        self._lock = threading.Lock()
        self._use_set_report = False
        threading.Thread(target=self._write, name="barra-scrivi", daemon=True).start()
        threading.Thread(target=self._read, name="barra-leggi", daemon=True).start()

    # --- dal thread del lettore -----------------------------------------------------------------

    def write(self, cells: list[int], cursor: int | None) -> None:
        self._line = (list(cells[:self.cells]) + [0] * max(0, self.cells - len(cells)), cursor)
        self._new.set()

    def close(self) -> None:
        """Si può chiamare da qualunque thread: ognuno dei due thread chiude il suo handle uscendo."""
        self._closed = True
        self._new.set()

    def _exits(self, h: int) -> None:
        _win()[2].CloseHandle(h)
        with self._lock:
            self._alive -= 1
            last = self._alive == 0
        if last:
            self._d.release()

    # --- scrittura -------------------------------------------------------------------------------

    def _write(self) -> None:
        try:
            self._write_while_open()
        finally:
            self._exits(self._hs)

    def _write_while_open(self) -> None:
        on, last = True, None
        while not self._closed:
            line = self._line
            blinks = self.blinks and line is not None and line[1] is not None
            arrived = self._new.wait(BLINK if blinks else None)
            self._new.clear()
            if self._closed:
                return
            line = self._line
            if line is None:
                continue
            on = True if arrived else (not on if blinks else True)
            cells = with_cursor(line[0], line[1], on)
            if cells == last:
                continue
            try:
                self._send(cells)
                last = cells
            except OSError as e:
                if not self._closed:
                    log.warning("Scrittura sulla barra non riuscita: %s", e)
                    self._lost()
                return

    def _send(self, cells: list[int]) -> None:
        lines = [(r.ReportID, r.LinkCollection, r.u.UsageMin, r.ReportCount) for r in self._lines]
        for rid, chunks in per_report(lines, cells):
            self._send_report(rid, chunks)

    def _send_report(self, rid: int, chunks: list) -> None:
        hid, __, k32 = _win()
        n = self._d.caps.OutputReportByteLength
        report = (ctypes.c_ubyte * n)()
        report[0] = rid
        for collection, use, chunk in chunks:
            data = (ctypes.c_ubyte * len(chunk))(*chunk)
            st = hid.HidP_SetUsageValueArray(_OUTPUT, PAGE, collection, use, data, len(chunk), self._d.pp, report, n)
            if st != _HIDP_OK:
                raise OSError(f"HidP_SetUsageValueArray: 0x{st & 0xFFFFFFFF:08X}")
        if not self._use_set_report:
            written = wintypes.DWORD()
            if k32.WriteFile(self._hs, report, n, ctypes.byref(written), None):
                return
            log.info("WriteFile sulla barra non riuscita (errore %d): provo HidD_SetOutputReport",
                     ctypes.get_last_error())
            self._use_set_report = True
        if not hid.HidD_SetOutputReport(self._hs, report, n):
            raise OSError(f"HidD_SetOutputReport failed (error {ctypes.get_last_error()})")

    # --- lettura ---------------------------------------------------------------------------------

    def _read(self) -> None:
        try:
            self._read_while_open()
        finally:
            self._exits(self._hl)

    def _report(self, buf, n: int, ov: _OVERLAPPED) -> int | None:
        """Un rapporto in buf: quanti byte. None se la barra è chiusa o persa."""
        __, __, k32 = _win()
        read_back = wintypes.DWORD()
        if not k32.ReadFile(self._hl, buf, n, None, ctypes.byref(ov)):
            err = ctypes.get_last_error()
            if err != _IN_PROGRESS:
                if not self._closed:
                    log.warning("Lettura dalla barra non riuscita (errore %d)", err)
                    self._lost()
                return None
        while k32.WaitForSingleObject(ov.hEvent, 500) == _WAIT_TIMEOUT:
            if self._closed:
                k32.CancelIoEx(self._hl, ctypes.byref(ov))
                k32.GetOverlappedResult(self._hl, ctypes.byref(ov), ctypes.byref(read_back), True)
                return None
        if not k32.GetOverlappedResult(self._hl, ctypes.byref(ov), ctypes.byref(read_back), False):
            if not self._closed:
                log.warning("Lettura dalla barra non riuscita (errore %d)", ctypes.get_last_error())
                self._lost()
            return None
        return read_back.value

    def _read_while_open(self) -> None:
        hid, __, k32 = _win()
        n = self._d.caps.InputReportByteLength
        if not n:
            log.info("La barra non manda rapporti di tasti")
            return
        max_count = hid.HidP_MaxDataListLength(_INPUT, self._d.pp) or 64
        buf = (ctypes.c_ubyte * n)()
        event = k32.CreateEventW(None, True, False, None)
        try:
            while not self._closed:
                ov = _OVERLAPPED(hEvent=event)
                read_back = self._report(buf, n, ov)
                if read_back is None:
                    return
                self._interpret(buf, read_back, max_count)
        finally:
            k32.CloseHandle(event)

    def _interpret(self, buf, read_back: int, max_count: int) -> None:
        hid, __, __ = _win()
        data = (HIDP_DATA * max_count)()
        amount = wintypes.ULONG(max_count)
        st = hid.HidP_GetData(_INPUT, data, ctypes.byref(amount), self._d.pp, buf, read_back)
        if st != _HIDP_OK:
            log.info("Rapporto della barra non letto (0x%08X): %s", st & 0xFFFFFFFF, bytes(buf[:read_back]).hex())
            return
        down = frozenset(d.DataIndex for d in data[:amount.value]
                        if d.DataIndex in self._meaning and d.RawValue & 0xFF)
        unknown_pieces = [d.DataIndex for d in data[:amount.value] if d.DataIndex not in self._meaning]
        if unknown_pieces:
            log.debug("Dati della barra senza significato: %s", unknown_pieces)
        g = self._chords.report(down, self._meaning)
        if g is not None:
            try:
                self._on_gesture(g)
            except Exception:
                log.exception("Gesto della barra non gestito")

    def _lost(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self._new.set()
        self._on_lost(self)


class Finder:
    """Cerca la barra e la tiene collegata. Parla con il lettore solo con `manda`."""

    def __init__(self, send: Callable[[tuple], None], blinks: bool = True, each: float = EVERY,
                 vendors: bool = False, exclude: set[str] | None = None, driver: str = "auto",
                 port: str = "auto", brltty: bool = False):
        self._send, self.blinks, self._every = send, blinks, each
        self.vendors = vendors       # prima i driver dei produttori (braille_produttori/, sperimentali)
        # Scelti a mano (braille.driver, braille.porta): solo quella famiglia, e su quella porta se c'è.
        self.driver, self.port = driver or "auto", (port or "auto").upper()
        self.brltty = brltty               # ultimo tentativo: BRLTTY, se gira sul PC (braille_brlapi.py)
        self._brltty_said = False
        self._brltty_after = 0.0            # senza BRLTTY si riprova ogni tanto, non a ogni giro
        self._port_said = False
        self._bt_after: dict[str, float] = {}     # porte Bluetooth: quando riprovarle (una barra spenta si accende dopo)
        self._unsupported: set[tuple[int, int]] = set()   # già dette, finché restano collegate
        self._seen_usb: set[tuple[int, int]] = set()
        self._usb_after = 0.0
        self._hid_after: dict[str, float] = {}   # dispositivi HID che non si aprono: si riprovano ogni tanto
        self._modules: list | None = None
        self._discarded_vendors: set[str] = set()
        self._tries: dict[str, int] = {}    # barre dei produttori che non hanno risposto, e quante volte
        self._lock = threading.Lock()         # self.barra fra il thread che cerca e chi la perde o ferma
        self._lost_early: set[int] = set()    # barre perse mentre si stavano ancora collegando
        # Porte da non toccare mai: la scheda di Grillo (scheda.porta). Il chip FTDI di Help Tech è anche in
        # tante altre schede, e mandargli i comandi di una barra le disturberebbe.
        self._exclude = {p.upper() for p in (exclude or ()) if p}
        self._stop = threading.Event()
        self._wake = threading.Event()
        self.bar: Bar | None = None
        self._discarded: set[str] = set()   # dispositivi già visti che non sono barre
        self._busy: set[str] = set()   # barre che un altro programma tiene aperte: si dice una volta
        threading.Thread(target=self._run, name="barra-cerca", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        with self._lock:
            b, self.bar = self.bar, None
        if b:
            b.close()

    def _run(self) -> None:
        if sys.platform != "win32":
            return
        log.info("Cerco una barra braille HID")
        while not self._stop.is_set():
            if self.bar is None:
                try:
                    self._find()
                    self._warn_unsupported()
                except Exception:
                    log.exception("Ricerca della barra non riuscita")
            self._wake.wait(self._every)
            self._wake.clear()

    def _find(self) -> None:
        if self.driver == "brltty":
            self._try_brltty(say_it=True)
            return
        if self.driver not in ("auto", "hid"):
            if self.port != "AUTO":
                self._try_port()
            else:
                self._try_vendors(only=self.driver)
            return
        if self.driver == "auto" and self.vendors and self._try_vendors():
            return
        hid, __, k32 = _win()
        present_ones = paths()
        self._discarded &= set(present_ones)
        self._busy &= set(present_ones)
        for p in present_ones:
            if p in self._discarded or self._stop.is_set():
                continue
            h, err = _open(p, 0)  # solo per chiedere: si apre anche una tastiera o un mouse
            if h is None:
                self._discarded.add(p)
                continue
            try:
                d = _Descriptor(h)
            except OSError:
                k32.CloseHandle(h)
                self._discarded.add(p)
                continue
            braille = d.braille()
            attr = _HIDD_ATTRIBUTES(Size=ctypes.sizeof(_HIDD_ATTRIBUTES))
            hid.HidD_GetAttributes(h, ctypes.byref(attr))
            name = " ".join(x for x in (_string(h, "HidD_GetManufacturerString"),
                                        _string(h, "HidD_GetProductString")) if x) or "barra braille"
            d.release()
            k32.CloseHandle(h)
            if not braille:
                self._discarded.add(p)
                continue
            log.info("Trovata %s (VID %04X PID %04X, versione %04X): %s", name, attr.VendorID, attr.ProductID,
                     attr.VersionNumber, p)
            if self._connect(p, name):
                return
        if (self.driver == "auto" and self.brltty and self.bar is None and not self._stop.is_set()
                and time.monotonic() >= self._brltty_after):
            if not self._try_brltty():
                self._brltty_after = time.monotonic() + 30.0

    def _connect(self, p: str, name: str) -> bool:
        __, __, k32 = _win()
        hs, err = _open(p, _GENERIC_READ | _GENERIC_WRITE)
        hl = None
        if hs is not None:
            hl, err = _open(p, _GENERIC_READ, _OVERLAPPED_FLAG)
        if hs is None or hl is None:
            if hs is not None:
                k32.CloseHandle(hs)
            log.warning("Non riesco ad aprire %s (errore %d)", name, err)
            if err in (_ERROR_SHARING, _ERROR_ACCESS) and p not in self._busy:
                self._busy.add(p)
                self._send(("barra_avviso", _("Braille display {name} is in use by another program").format(name=name)))
            return False
        try:
            d = _Descriptor(hs)
            bar = Bar(p, hs, hl, d, name, self._gesture, self._lost, self.blinks)
        except Exception as e:
            log.warning("La barra %s non si può usare: %s", name, e)
            k32.CloseHandle(hs)
            k32.CloseHandle(hl)
            self._discarded.add(p)
            return False
        return self._keep(bar)

    def _try_brltty(self, say_it: bool = False) -> bool:
        """BRLTTY, se gira: la barra che tiene lui (le famiglie che Grillo non sa usare da solo). Senza BRLTTY la
        pipe non c'è e il tentativo costa pochissimo."""
        from . import braille_brlapi

        with self._lock:
            self._lost_early.clear()
        try:
            bar = braille_brlapi.Driver(self._gesture, self._lost, self.blinks)
        except Exception as e:
            (log.warning if say_it and not self._brltty_said else log.debug)("BRLTTY not available: %s", e)
            if say_it and not self._brltty_said:
                self._brltty_said = True
                self._send(("barra_avviso", _("BRLTTY is not answering: check that it is installed and on. I will keep trying")))
            return False
        self._brltty_said = False
        return self._keep(bar)

    def _warn_unsupported(self) -> None:
        """Una barra che Grillo riconosce ma non sa usare: lo dice una volta, appena la si collega."""
        if self.bar is not None:
            return
        from . import braille_io

        now = time.monotonic()
        if now < self._usb_after:
            return
        self._usb_after = now + 10.0   # l'elenco di tutti i dispositivi USB costa: non a ogni giro
        present_ones = {vp for vp in braille_io.usb_present() if vp[0] in braille_io.UNSUPPORTED}
        self._unsupported &= present_ones
        seen_before, self._seen_usb = self._seen_usb, present_ones
        for vid, pid in sorted(present_ones - self._unsupported):
            # Solo se c'era già al giro prima e intanto non si è collegata: una Focus recente appena attaccata
            # compare come USB un attimo prima della sua parte HID, che Grillo poi usa.
            if (vid, pid) in seen_before:
                self._unsupported.add((vid, pid))
                log.info("Barra non supportata collegata: %04X:%04X", vid, pid)
                self._send(("barra_avviso", braille_io.unsupported_warning(vid)))

    def _loaded_modules(self, only: str | None = None) -> list:
        from . import braille_vendors

        if self._modules is None:
            self._modules = braille_vendors.driver()
            log.info("Driver dei produttori: %s", ", ".join(m.NAME for m in self._modules) or "nessuno")
        return [m for m in self._modules if only is None or m.__name__.rsplit(".", 1)[-1] == only]

    def _try_port(self) -> bool:
        """La famiglia e la porta scelte a mano (una barra via Bluetooth, o su un cavo seriale): si prova quella,
        finché la barra non risponde."""
        from . import braille_io

        app_modules = self._loaded_modules(self.driver)
        if not app_modules:
            return False
        m = app_modules[0]
        t = braille_io.Found("seriale", 0, 0, self.port, f"{m.NAME} su {self.port}")
        with self._lock:
            self._lost_early.clear()
        try:
            bar = m.Driver(t, self._gesture, self._lost, self.blinks)
        except Exception as e:
            (log.debug if self._port_said else log.warning)("Driver %s sulla porta %s: %s", m.NAME, self.port, e)
            if not self._port_said:
                self._port_said = True
                self._send(("barra_avviso", _("No {name} display answers on port {port}. I will keep trying").format(
                    name=m.NAME, port=self.port)))
            return False
        self._port_said = False
        return self._keep(bar)

    def _try_vendors(self, only: str | None = None) -> bool:
        """Le barre con il protocollo del produttore, riconosciute da VID e PID come fa NVDA. solo: una famiglia
        scelta a mano (braille.driver)."""
        from . import braille_io, braille_vendors

        with self._lock:
            self._lost_early.clear()   # solo quelle perse durante questo giro contano
        chosen_modules = self._loaded_modules(only)
        now = time.monotonic()
        skip = self._discarded_vendors | {p for p, when in self._hid_after.items() if now < when}
        failed: set[str] = set()
        serials, bluetooth = braille_io.ports_present()
        found_ones = braille_io.hid_present(skip, failed) + serials + bluetooth
        for p in failed:
            self._hid_after[p] = now + 30.0
        present_ones = {t.where for t in found_ones} | set(paths())
        self._discarded_vendors &= present_ones
        now = time.monotonic()
        for t in found_ones:
            if t.where in self._discarded_vendors or t.where.upper() in self._exclude or self._stop.is_set():
                continue
            if t.bluetooth and now < self._bt_after.get(t.where, 0.0):
                continue
            app_modules = braille_vendors.for_device(t, chosen_modules)
            if not app_modules:
                if t.bluetooth and not t.name:
                    self._bt_after[t.where] = now + 30.0   # il nome dell'abbinamento non si legge ancora: dopo
                else:
                    self._discarded_vendors.add(t.where)   # non è di nessuna famiglia: non si riapre finché resta attaccato
                continue
            log.info("Possibile barra %s: %s", "/".join(m.NAME for m in app_modules), t)
            retry = False
            for m in app_modules:
                try:
                    bar = m.Driver(t, self._gesture, self._lost, self.blinks)
                except OSError as e:
                    log.warning("Driver %s su %s: %s", m.NAME, t.where, e)
                    if e.errno in (_ERROR_SHARING, _ERROR_ACCESS):
                        retry = True   # la tiene un altro lettore: quando la lascia, la si prende
                        if t.where not in self._busy:
                            self._busy.add(t.where)
                            self._send(("barra_avviso",
                                         _("Braille display {name} is in use by another program").format(name=t.name or m.NAME)))
                    elif "no response" in str(e):
                        retry = True   # appena attaccata, o ancora accesa a metà: si riprova qualche volta
                    continue
                except Exception:
                    log.exception("Driver %s su %s non riuscito", m.NAME, t.where)
                    continue
                if self._keep(bar):
                    self._tries.pop(t.where, None)
                    return True
            if t.bluetooth:
                # Abbinata ma spenta o lontana: la porta resta, si riprova ogni tanto (aprirla costa secondi).
                self._bt_after[t.where] = time.monotonic() + 30.0
                continue
            n = self._tries.get(t.where, 0) + 1
            if retry and n < 3 or t.where in self._busy:
                self._tries[t.where] = n
            else:
                self._tries.pop(t.where, None)
                self._discarded_vendors.add(t.where)
        return False

    def _keep(self, bar) -> bool:
        """La barra appena collegata diventa quella di Grillo, se nel frattempo non si è persa e nessuno ha
        fermato la ricerca."""
        with self._lock:
            lost = id(bar) in self._lost_early
            self._lost_early.discard(id(bar))
            if lost or self._stop.is_set():
                keep = False
            else:
                self.bar, keep = bar, True
        if not keep:
            bar.close()
            return False
        self._send(("barra", bar))
        return True

    def _gesture(self, g: Gesture) -> None:
        self._send(("barra_tasti", g, time.perf_counter()))

    def _lost(self, bar) -> None:
        with self._lock:
            if bar is not self.bar:
                # Ancora in collegamento (o già sostituita): la ricerca la scarta appena finisce di collegarla.
                self._lost_early.add(id(bar))
                return
            self.bar = None
        bar.close()
        log.info("Barra %s scollegata", bar.name)
        self._send(("barra", None))
        self._wake.set()
