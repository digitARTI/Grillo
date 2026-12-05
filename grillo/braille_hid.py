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

log = logging.getLogger("grillo.barra")

PAGINA = 0x41
RIGA, CELLA_8, CELLA_6, NUMERO_CELLE = 0x02, 0x03, 0x04, 0x05
INSTRADAMENTO_1, INSTRADAMENTO_2, INSTRADAMENTO_3 = 0xFA, 0xFB, 0xFC
TASTO_INSTRADAMENTO = 0x100
CURSORE = 0xC0                # punti 7 e 8
LAMPEGGIO = 0.5               # secondi tra acceso e spento
OGNI = 3.0                    # secondi tra una ricerca e l'altra

# I nomi dei tasti dello standard (pagina 0x41), come li chiama Grillo.
NOMI = {0x201: "punto1", 0x202: "punto2", 0x203: "punto3", 0x204: "punto4", 0x205: "punto5", 0x206: "punto6",
        0x207: "punto7", 0x208: "punto8", 0x209: "spazio", 0x20A: "spazio_sinistro", 0x20B: "spazio_destro",
        0x210: "joystick_centro", 0x211: "joystick_su", 0x212: "joystick_giu", 0x213: "joystick_sinistra",
        0x214: "joystick_destra", 0x215: "dpad_centro", 0x216: "dpad_su", 0x217: "dpad_giu",
        0x218: "dpad_sinistra", 0x219: "dpad_destra", 0x21A: "indietro", 0x21B: "avanti",
        0x21C: "bilanciere_su", 0x21D: "bilanciere_giu", 0x21E: "bilanciere_premuto"}


@dataclasses.dataclass(frozen=True)
class Gesto:
    """Una combinazione di tasti della barra: i nomi (NOMI, o «pagina:uso» per quelli fuori standard) e le
    celle dei tasti di instradamento premuti."""
    tasti: frozenset[str]
    celle: tuple[int, ...] = ()

    def __str__(self) -> str:
        nomi = sorted(self.tasti) + [f"instrada{c + 1}" for c in self.celle]
        return "+".join(nomi) or "nessuno"


@dataclasses.dataclass(frozen=True)
class Pulsante:
    """Che cosa vuol dire un indice di dati (DataIndex) di un rapporto: il tasto o la cella."""
    nome: str | None
    cella: int | None = None


def pulsanti(caps: list[dict]) -> dict[int, Pulsante]:
    """Dai pulsanti del descrittore (HIDP_BUTTON_CAPS, come dizionari: pagina, uso_min, uso_max, indice_min,
    indice_max, collezione, uso_collezione) a DataIndex -> Pulsante.

    Windows dà le capacità in ordine inverso, e i tasti di instradamento a volte come un intervallo di usi
    (bit da 1 che Windows unisce): qualunque cosa sta in una collezione «Router Set 1» è un tasto di
    instradamento (lezione di NVDA, PR 18248). La cella si conta di seguito in tutte le collezioni «Router Set 1»:
    su una barra a più righe con una collezione per riga, la prima cella della seconda riga viene dopo l'ultima
    della prima, come le celle che si scrivono (per_rapporto). Gli altri insiemi di instradamento (2 e 3) per ora
    si nominano e basta."""
    out: dict[int, Pulsante] = {}
    celle_viste = 0
    for c in reversed(caps):
        n = c["indice_max"] - c["indice_min"] + 1
        for k in range(n):
            indice = c["indice_min"] + k
            uso = c["uso_min"] + k if c["uso_max"] > c["uso_min"] else c["uso_min"]
            if c.get("uso_collezione") == INSTRADAMENTO_1 and c.get("pagina_collezione", PAGINA) == PAGINA:
                out[indice] = Pulsante(None, celle_viste)
                celle_viste += 1
            elif c["pagina"] == PAGINA and uso in NOMI:
                out[indice] = Pulsante(NOMI[uso])
            elif c["pagina"] == PAGINA and c.get("uso_collezione") in (INSTRADAMENTO_2, INSTRADAMENTO_3):
                out[indice] = Pulsante(f"instradamento{c['uso_collezione'] - INSTRADAMENTO_1 + 1}_{k}")
            else:
                out[indice] = Pulsante(f"{c['pagina']:X}:{uso:X}")
    return out


def per_rapporto(righe: list[tuple[int, int, int, int]], celle: list[int]) -> list[tuple[int, list]]:
    """Le celle di tutta la barra (una riga dopo l'altra) divise per rapporto d'uscita. righe: per ogni riga del
    descrittore (numero del rapporto, collezione, uso, quante celle), nell'ordine delle righe. Restituisce
    [(numero del rapporto, [(collezione, uso, celle della riga), ...]), ...]: le righe che stanno nello stesso
    rapporto si scrivono insieme (come in NVDA), le altre in rapporti a parte."""
    out: list[tuple[int, list]] = []
    da = 0
    for rid, coll, uso, n in righe:
        pezzo = list(celle[da:da + n]) + [0] * max(0, da + n - len(celle))
        da += n
        if out and out[-1][0] == rid:
            out[-1][1].append((coll, uso, pezzo))
        else:
            out.append((rid, [(coll, uso, pezzo)]))
    return out


class Accordi:
    """Dai tasti premuti in ogni rapporto ai gesti: si manda la combinazione quando il numero di tasti
    giù cala, poi si ignorano gli altri rilasci della stessa combinazione (come in NVDA)."""

    def __init__(self):
        self._giu: frozenset[int] = frozenset()
        self._ignora = False

    def rapporto(self, giu: frozenset[int], significato: dict[int, Pulsante]) -> Gesto | None:
        gesto = None
        if len(giu) > len(self._giu):
            self._ignora = False
        elif len(giu) < len(self._giu) and not self._ignora:
            tasti = [significato[i] for i in self._giu if i in significato]
            gesto = Gesto(frozenset(p.nome for p in tasti if p.nome),
                          tuple(sorted(p.cella for p in tasti if p.cella is not None)))
            self._ignora = True
        self._giu = giu
        return gesto


def con_cursore(celle: list[int], cursore: int | None, acceso: bool) -> list[int]:
    if cursore is None or not acceso or not 0 <= cursore < len(celle):
        return celle
    out = list(celle)
    out[cursore] |= CURSORE
    return out


# --- Windows: hid.dll, SetupAPI, kernel32 -------------------------------------------------------

_HIDP_OK = 0x00110000
_INPUT, _OUTPUT = 0, 1
_GENERIC_READ, _GENERIC_WRITE = 0x80000000, 0x40000000
_CONDIVISO = 0x00000001 | 0x00000002      # FILE_SHARE_READ | FILE_SHARE_WRITE
_OPEN_EXISTING = 3
_DIGCF = 0x00000002 | 0x00000010          # DIGCF_PRESENT | DIGCF_DEVICEINTERFACE
_INVALIDO = ctypes.c_void_p(-1).value
_ERRORE_CONDIVISIONE, _ERRORE_ACCESSO = 32, 5
_SOVRAPPOSTO = 0x40000000                 # FILE_FLAG_OVERLAPPED: la lettura non blocca il thread per sempre
_IN_CORSO, _ATTESA_SCADUTA = 997, 258     # ERROR_IO_PENDING, WAIT_TIMEOUT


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


class _Intervallo(ctypes.Structure):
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
                ("Reserved", ctypes.c_uint32 * 9), ("u", _Intervallo)]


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
                ("PhysicalMin", ctypes.c_int32), ("PhysicalMax", ctypes.c_int32), ("u", _Intervallo)]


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


def percorsi() -> list[str]:
    """I percorsi di tutti i dispositivi HID presenti."""
    hid, setup, _ = _win()
    guid = _GUID()
    hid.HidD_GetHidGuid(ctypes.byref(guid))
    h = setup.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, _DIGCF)
    if not h or h == _INVALIDO:
        return []
    out = []
    try:
        i = 0
        while True:
            dati = _SP_DEVICE_INTERFACE_DATA(cbSize=ctypes.sizeof(_SP_DEVICE_INTERFACE_DATA))
            if not setup.SetupDiEnumDeviceInterfaces(h, None, ctypes.byref(guid), i, ctypes.byref(dati)):
                break
            i += 1
            serve = wintypes.DWORD()
            setup.SetupDiGetDeviceInterfaceDetailW(h, ctypes.byref(dati), None, 0, ctypes.byref(serve), None)
            if not serve.value:
                continue
            buf = ctypes.create_string_buffer(serve.value)
            # SP_DEVICE_INTERFACE_DETAIL_DATA_W: cbSize vale 8 a 64 bit, 6 a 32 (un DWORD e un WCHAR, allineati).
            ctypes.c_uint32.from_buffer(buf).value = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            if setup.SetupDiGetDeviceInterfaceDetailW(h, ctypes.byref(dati), buf, serve, None, None):
                out.append(ctypes.wstring_at(ctypes.addressof(buf) + 4))
    finally:
        setup.SetupDiDestroyDeviceInfoList(h)
    return out


def _apri(percorso: str, accesso: int, flag: int = 0) -> tuple[int | None, int]:
    _, _, k32 = _win()
    h = k32.CreateFileW(percorso, accesso, _CONDIVISO, None, _OPEN_EXISTING, flag, None)
    if not h or h == _INVALIDO:
        return None, ctypes.get_last_error()
    return h, 0


def _stringa(h: int, f: str) -> str:
    hid, _, _ = _win()
    buf = ctypes.create_unicode_buffer(256)
    return buf.value.strip() if getattr(hid, f)(h, buf, ctypes.sizeof(buf)) else ""


class _Descrittore:
    """Quello che hid.dll sa di un dispositivo: capacità, celle, pulsanti."""

    def __init__(self, h: int):
        hid, _, _ = _win()
        self.pp = ctypes.c_void_p()
        if not hid.HidD_GetPreparsedData(h, ctypes.byref(self.pp)):
            raise OSError("HidD_GetPreparsedData non riuscita")
        self.caps = HIDP_CAPS()
        if hid.HidP_GetCaps(self.pp, ctypes.byref(self.caps)) != _HIDP_OK:
            self.libera()
            raise OSError("HidP_GetCaps non riuscita")

    def braille(self) -> bool:
        return self.caps.UsagePage == PAGINA

    def valori(self, tipo: int) -> list:
        hid, _, _ = _win()
        n = self.caps.NumberOutputValueCaps if tipo == _OUTPUT else self.caps.NumberInputValueCaps
        if not n:
            return []
        arr, quanti = (HIDP_VALUE_CAPS * n)(), wintypes.USHORT(n)
        if hid.HidP_GetValueCaps(tipo, arr, ctypes.byref(quanti), self.pp) != _HIDP_OK:
            return []
        return list(arr[:quanti.value])

    def bottoni(self) -> list:
        hid, _, _ = _win()
        n = self.caps.NumberInputButtonCaps
        if not n:
            return []
        arr, quanti = (HIDP_BUTTON_CAPS * n)(), wintypes.USHORT(n)
        if hid.HidP_GetButtonCaps(_INPUT, arr, ctypes.byref(quanti), self.pp) != _HIDP_OK:
            return []
        return list(arr[:quanti.value])

    def libera(self) -> None:
        if self.pp:
            _win()[0].HidD_FreePreparsedData(self.pp)
            self.pp = ctypes.c_void_p()


class Barra:
    """Una barra HID braille aperta. `celle`, `nome`, `scrivi(celle, cursore)`, `chiudi()`."""

    def __init__(self, percorso: str, h_scrivi: int, h_leggi: int, d: _Descrittore, nome: str,
                 su_gesto: Callable[[Gesto], None], su_persa: Callable[["Barra"], None],
                 lampeggia: bool = True):
        self.percorso, self.nome, self._d = percorso, nome, d
        self._hs, self._hl = h_scrivi, h_leggi
        self._su_gesto, self._su_persa = su_gesto, su_persa
        self.lampeggia = lampeggia
        righe = [v for v in d.valori(_OUTPUT) if v.UsagePage == PAGINA and v.LinkUsage == RIGA
                 and v.u.UsageMin in (CELLA_8, CELLA_6) and v.ReportCount > 0]
        if not righe:
            raise OSError("la barra non ha righe di celle nel descrittore")
        # Le barre a più righe (Monarch, Dot Pad come HID): tutte le righe, se hanno le stesse celle (come NVDA);
        # il testo continua da una riga all'altra.
        uguali = [r for r in righe if r.ReportCount == righe[0].ReportCount]
        if len(uguali) != len(righe):
            log.warning("Righe di lunghezze diverse (%s): uso solo la prima", [r.ReportCount for r in righe])
            uguali = righe[:1]
        self._righe = uguali
        self.righe, self.colonne = len(uguali), uguali[0].ReportCount
        self.celle = self.righe * self.colonne
        self._significato = pulsanti([{
            "pagina": b.UsagePage, "uso_min": b.u.UsageMin, "uso_max": b.u.UsageMax if b.IsRange else b.u.UsageMin,
            "indice_min": b.u.DataIndexMin, "indice_max": b.u.DataIndexMax if b.IsRange else b.u.DataIndexMin,
            "collezione": b.LinkCollection, "uso_collezione": b.LinkUsage, "pagina_collezione": b.LinkUsagePage,
        } for b in d.bottoni()])
        log.info("Barra %s: %d righe da %d celle, rapporti uscita %d byte, ingresso %d byte, %d tasti noti",
                 nome, self.righe, self.colonne, d.caps.OutputReportByteLength, d.caps.InputReportByteLength,
                 len(self._significato))
        log.info("Tasti della barra: %s", ", ".join(
            f"{i}={p.nome or f'cella{p.cella + 1}'}" for i, p in sorted(self._significato.items())))
        self._accordi = Accordi()
        self._riga: tuple[list[int], int | None] | None = None
        self._nuova = threading.Event()
        self._chiusa = False
        self._vivi = 2                     # i thread ancora aperti: l'ultimo che esce libera il descrittore
        self._blocco = threading.Lock()
        self._usa_set_report = False
        threading.Thread(target=self._scrivi, name="barra-scrivi", daemon=True).start()
        threading.Thread(target=self._leggi, name="barra-leggi", daemon=True).start()

    # --- dal thread del lettore -----------------------------------------------------------------

    def scrivi(self, celle: list[int], cursore: int | None) -> None:
        self._riga = (list(celle[:self.celle]) + [0] * max(0, self.celle - len(celle)), cursore)
        self._nuova.set()

    def chiudi(self) -> None:
        """Si può chiamare da qualunque thread: ognuno dei due thread chiude il suo handle uscendo."""
        self._chiusa = True
        self._nuova.set()

    def _esce(self, h: int) -> None:
        _win()[2].CloseHandle(h)
        with self._blocco:
            self._vivi -= 1
            ultimo = self._vivi == 0
        if ultimo:
            self._d.libera()

    # --- scrittura -------------------------------------------------------------------------------

    def _scrivi(self) -> None:
        try:
            self._scrivi_finche_aperta()
        finally:
            self._esce(self._hs)

    def _scrivi_finche_aperta(self) -> None:
        acceso, ultima = True, None
        while not self._chiusa:
            riga = self._riga
            lampeggia = self.lampeggia and riga is not None and riga[1] is not None
            arrivata = self._nuova.wait(LAMPEGGIO if lampeggia else None)
            self._nuova.clear()
            if self._chiusa:
                return
            riga = self._riga
            if riga is None:
                continue
            acceso = True if arrivata else (not acceso if lampeggia else True)
            celle = con_cursore(riga[0], riga[1], acceso)
            if celle == ultima:
                continue
            try:
                self._manda(celle)
                ultima = celle
            except OSError as e:
                if not self._chiusa:
                    log.warning("Scrittura sulla barra non riuscita: %s", e)
                    self._persa()
                return

    def _manda(self, celle: list[int]) -> None:
        righe = [(r.ReportID, r.LinkCollection, r.u.UsageMin, r.ReportCount) for r in self._righe]
        for rid, pezzi in per_rapporto(righe, celle):
            self._manda_rapporto(rid, pezzi)

    def _manda_rapporto(self, rid: int, pezzi: list) -> None:
        hid, _, k32 = _win()
        n = self._d.caps.OutputReportByteLength
        rapporto = (ctypes.c_ubyte * n)()
        rapporto[0] = rid
        for coll, uso, pezzo in pezzi:
            dati = (ctypes.c_ubyte * len(pezzo))(*pezzo)
            st = hid.HidP_SetUsageValueArray(_OUTPUT, PAGINA, coll, uso, dati, len(pezzo), self._d.pp, rapporto, n)
            if st != _HIDP_OK:
                raise OSError(f"HidP_SetUsageValueArray: 0x{st & 0xFFFFFFFF:08X}")
        if not self._usa_set_report:
            scritti = wintypes.DWORD()
            if k32.WriteFile(self._hs, rapporto, n, ctypes.byref(scritti), None):
                return
            log.info("WriteFile sulla barra non riuscita (errore %d): provo HidD_SetOutputReport",
                     ctypes.get_last_error())
            self._usa_set_report = True
        if not hid.HidD_SetOutputReport(self._hs, rapporto, n):
            raise OSError(f"HidD_SetOutputReport non riuscita (errore {ctypes.get_last_error()})")

    # --- lettura ---------------------------------------------------------------------------------

    def _leggi(self) -> None:
        try:
            self._leggi_finche_aperta()
        finally:
            self._esce(self._hl)

    def _rapporto(self, buf, n: int, ov: _OVERLAPPED) -> int | None:
        """Un rapporto in buf: quanti byte. None se la barra è chiusa o persa."""
        _, _, k32 = _win()
        letti = wintypes.DWORD()
        if not k32.ReadFile(self._hl, buf, n, None, ctypes.byref(ov)):
            err = ctypes.get_last_error()
            if err != _IN_CORSO:
                if not self._chiusa:
                    log.warning("Lettura dalla barra non riuscita (errore %d)", err)
                    self._persa()
                return None
        while k32.WaitForSingleObject(ov.hEvent, 500) == _ATTESA_SCADUTA:
            if self._chiusa:
                k32.CancelIoEx(self._hl, ctypes.byref(ov))
                k32.GetOverlappedResult(self._hl, ctypes.byref(ov), ctypes.byref(letti), True)
                return None
        if not k32.GetOverlappedResult(self._hl, ctypes.byref(ov), ctypes.byref(letti), False):
            if not self._chiusa:
                log.warning("Lettura dalla barra non riuscita (errore %d)", ctypes.get_last_error())
                self._persa()
            return None
        return letti.value

    def _leggi_finche_aperta(self) -> None:
        hid, _, k32 = _win()
        n = self._d.caps.InputReportByteLength
        if not n:
            log.info("La barra non manda rapporti di tasti")
            return
        quanti_max = hid.HidP_MaxDataListLength(_INPUT, self._d.pp) or 64
        buf = (ctypes.c_ubyte * n)()
        evento = k32.CreateEventW(None, True, False, None)
        try:
            while not self._chiusa:
                ov = _OVERLAPPED(hEvent=evento)
                letti = self._rapporto(buf, n, ov)
                if letti is None:
                    return
                self._interpreta(buf, letti, quanti_max)
        finally:
            k32.CloseHandle(evento)

    def _interpreta(self, buf, letti: int, quanti_max: int) -> None:
        hid, _, _ = _win()
        dati = (HIDP_DATA * quanti_max)()
        quanti = wintypes.ULONG(quanti_max)
        st = hid.HidP_GetData(_INPUT, dati, ctypes.byref(quanti), self._d.pp, buf, letti)
        if st != _HIDP_OK:
            log.info("Rapporto della barra non letto (0x%08X): %s", st & 0xFFFFFFFF, bytes(buf[:letti]).hex())
            return
        giu = frozenset(d.DataIndex for d in dati[:quanti.value]
                        if d.DataIndex in self._significato and d.RawValue & 0xFF)
        ignoti = [d.DataIndex for d in dati[:quanti.value] if d.DataIndex not in self._significato]
        if ignoti:
            log.debug("Dati della barra senza significato: %s", ignoti)
        g = self._accordi.rapporto(giu, self._significato)
        if g is not None:
            try:
                self._su_gesto(g)
            except Exception:
                log.exception("Gesto della barra non gestito")

    def _persa(self) -> None:
        with self._blocco:
            if self._chiusa:
                return
            self._chiusa = True
        self._nuova.set()
        self._su_persa(self)


class Cercatore:
    """Cerca la barra e la tiene collegata. Parla con il lettore solo con `manda`."""

    def __init__(self, manda: Callable[[tuple], None], lampeggia: bool = True, ogni: float = OGNI,
                 produttori: bool = False, escludi: set[str] | None = None, driver: str = "auto",
                 porta: str = "auto", brltty: bool = False):
        self._manda, self.lampeggia, self._ogni = manda, lampeggia, ogni
        self.produttori = produttori       # prima i driver dei produttori (braille_produttori/, sperimentali)
        # Scelti a mano (braille.driver, braille.porta): solo quella famiglia, e su quella porta se c'è.
        self.driver, self.porta = driver or "auto", (porta or "auto").upper()
        self.brltty = brltty               # ultimo tentativo: BRLTTY, se gira sul PC (braille_brlapi.py)
        self._brltty_detto = False
        self._brltty_dopo = 0.0            # senza BRLTTY si riprova ogni tanto, non a ogni giro
        self._detto_porta = False
        self._bt_dopo: dict[str, float] = {}     # porte Bluetooth: quando riprovarle (una barra spenta si accende dopo)
        self._non_supportate: set[tuple[int, int]] = set()   # già dette, finché restano collegate
        self._visti_usb: set[tuple[int, int]] = set()
        self._usb_dopo = 0.0
        self._hid_dopo: dict[str, float] = {}   # dispositivi HID che non si aprono: si riprovano ogni tanto
        self._moduli: list | None = None
        self._scartati_prod: set[str] = set()
        self._tentativi: dict[str, int] = {}    # barre dei produttori che non hanno risposto, e quante volte
        self._blocco = threading.Lock()         # self.barra fra il thread che cerca e chi la perde o ferma
        self._perse_presto: set[int] = set()    # barre perse mentre si stavano ancora collegando
        # Porte da non toccare mai: la scheda di Grillo (scheda.porta). Il chip FTDI di Help Tech è anche in
        # tante altre schede, e mandargli i comandi di una barra le disturberebbe.
        self._escludi = {p.upper() for p in (escludi or ()) if p}
        self._ferma = threading.Event()
        self._sveglia = threading.Event()
        self.barra: Barra | None = None
        self._scartati: set[str] = set()   # dispositivi già visti che non sono barre
        self._occupati: set[str] = set()   # barre che un altro programma tiene aperte: si dice una volta
        threading.Thread(target=self._gira, name="barra-cerca", daemon=True).start()

    def ferma(self) -> None:
        self._ferma.set()
        self._sveglia.set()
        with self._blocco:
            b, self.barra = self.barra, None
        if b:
            b.chiudi()

    def _gira(self) -> None:
        if sys.platform != "win32":
            return
        log.info("Cerco una barra braille HID")
        while not self._ferma.is_set():
            if self.barra is None:
                try:
                    self._cerca()
                    self._avvisa_non_supportate()
                except Exception:
                    log.exception("Ricerca della barra non riuscita")
            self._sveglia.wait(self._ogni)
            self._sveglia.clear()

    def _cerca(self) -> None:
        if self.driver == "brltty":
            self._prova_brltty(dillo=True)
            return
        if self.driver not in ("auto", "hid"):
            if self.porta != "AUTO":
                self._prova_porta()
            else:
                self._prova_produttori(solo=self.driver)
            return
        if self.driver == "auto" and self.produttori and self._prova_produttori():
            return
        hid, _, k32 = _win()
        presenti = percorsi()
        self._scartati &= set(presenti)
        self._occupati &= set(presenti)
        for p in presenti:
            if p in self._scartati or self._ferma.is_set():
                continue
            h, err = _apri(p, 0)  # solo per chiedere: si apre anche una tastiera o un mouse
            if h is None:
                self._scartati.add(p)
                continue
            try:
                d = _Descrittore(h)
            except OSError:
                k32.CloseHandle(h)
                self._scartati.add(p)
                continue
            braille = d.braille()
            attr = _HIDD_ATTRIBUTES(Size=ctypes.sizeof(_HIDD_ATTRIBUTES))
            hid.HidD_GetAttributes(h, ctypes.byref(attr))
            nome = " ".join(x for x in (_stringa(h, "HidD_GetManufacturerString"),
                                        _stringa(h, "HidD_GetProductString")) if x) or "barra braille"
            d.libera()
            k32.CloseHandle(h)
            if not braille:
                self._scartati.add(p)
                continue
            log.info("Trovata %s (VID %04X PID %04X, versione %04X): %s", nome, attr.VendorID, attr.ProductID,
                     attr.VersionNumber, p)
            if self._collega(p, nome):
                return
        if (self.driver == "auto" and self.brltty and self.barra is None and not self._ferma.is_set()
                and time.monotonic() >= self._brltty_dopo):
            if not self._prova_brltty():
                self._brltty_dopo = time.monotonic() + 30.0

    def _collega(self, p: str, nome: str) -> bool:
        _, _, k32 = _win()
        hs, err = _apri(p, _GENERIC_READ | _GENERIC_WRITE)
        hl = None
        if hs is not None:
            hl, err = _apri(p, _GENERIC_READ, _SOVRAPPOSTO)
        if hs is None or hl is None:
            if hs is not None:
                k32.CloseHandle(hs)
            log.warning("Non riesco ad aprire %s (errore %d)", nome, err)
            if err in (_ERRORE_CONDIVISIONE, _ERRORE_ACCESSO) and p not in self._occupati:
                self._occupati.add(p)
                self._manda(("barra_avviso", f"La barra braille {nome} è usata da un altro programma"))
            return False
        try:
            d = _Descrittore(hs)
            barra = Barra(p, hs, hl, d, nome, self._gesto, self._persa, self.lampeggia)
        except Exception as e:
            log.warning("La barra %s non si può usare: %s", nome, e)
            k32.CloseHandle(hs)
            k32.CloseHandle(hl)
            self._scartati.add(p)
            return False
        return self._tieni(barra)

    def _prova_brltty(self, dillo: bool = False) -> bool:
        """BRLTTY, se gira: la barra che tiene lui (le famiglie che Grillo non sa usare da solo). Senza BRLTTY la
        pipe non c'è e il tentativo costa pochissimo."""
        from . import braille_brlapi

        with self._blocco:
            self._perse_presto.clear()
        try:
            barra = braille_brlapi.Driver(self._gesto, self._persa, self.lampeggia)
        except Exception as e:
            (log.warning if dillo and not self._brltty_detto else log.debug)("BRLTTY non disponibile: %s", e)
            if dillo and not self._brltty_detto:
                self._brltty_detto = True
                self._manda(("barra_avviso", "BRLTTY non risponde: controlla che sia installato e acceso. "
                                             "Continuo a provare"))
            return False
        self._brltty_detto = False
        return self._tieni(barra)

    def _avvisa_non_supportate(self) -> None:
        """Una barra che Grillo riconosce ma non sa usare: lo dice una volta, appena la si collega."""
        if self.barra is not None:
            return
        from . import braille_io

        adesso = time.monotonic()
        if adesso < self._usb_dopo:
            return
        self._usb_dopo = adesso + 10.0   # l'elenco di tutti i dispositivi USB costa: non a ogni giro
        presenti = {vp for vp in braille_io.usb_presenti() if vp[0] in braille_io.NON_SUPPORTATE}
        self._non_supportate &= presenti
        visti_prima, self._visti_usb = self._visti_usb, presenti
        for vid, pid in sorted(presenti - self._non_supportate):
            # Solo se c'era già al giro prima e intanto non si è collegata: una Focus recente appena attaccata
            # compare come USB un attimo prima della sua parte HID, che Grillo poi usa.
            if (vid, pid) in visti_prima:
                self._non_supportate.add((vid, pid))
                log.info("Barra non supportata collegata: %04X:%04X", vid, pid)
                self._manda(("barra_avviso", f"Hai collegato una barra {braille_io.NON_SUPPORTATE[vid]}"))

    def _moduli_caricati(self, solo: str | None = None) -> list:
        from . import braille_produttori

        if self._moduli is None:
            self._moduli = braille_produttori.driver()
            log.info("Driver dei produttori: %s", ", ".join(m.NOME for m in self._moduli) or "nessuno")
        return [m for m in self._moduli if solo is None or m.__name__.rsplit(".", 1)[-1] == solo]

    def _prova_porta(self) -> bool:
        """La famiglia e la porta scelte a mano (una barra via Bluetooth, o su un cavo seriale): si prova quella,
        finché la barra non risponde."""
        from . import braille_io

        moduli = self._moduli_caricati(self.driver)
        if not moduli:
            return False
        m = moduli[0]
        t = braille_io.Trovato("seriale", 0, 0, self.porta, f"{m.NOME} su {self.porta}")
        with self._blocco:
            self._perse_presto.clear()
        try:
            barra = m.Driver(t, self._gesto, self._persa, self.lampeggia)
        except Exception as e:
            (log.debug if self._detto_porta else log.warning)("Driver %s sulla porta %s: %s", m.NOME, self.porta, e)
            if not self._detto_porta:
                self._detto_porta = True
                self._manda(("barra_avviso", f"Nessuna barra {m.NOME} risponde sulla porta {self.porta}. "
                                             "Continuo a provare"))
            return False
        self._detto_porta = False
        return self._tieni(barra)

    def _prova_produttori(self, solo: str | None = None) -> bool:
        """Le barre con il protocollo del produttore, riconosciute da VID e PID come fa NVDA. solo: una famiglia
        scelta a mano (braille.driver)."""
        from . import braille_io, braille_produttori

        with self._blocco:
            self._perse_presto.clear()   # solo quelle perse durante questo giro contano
        moduli_scelti = self._moduli_caricati(solo)
        adesso = time.monotonic()
        salta = self._scartati_prod | {p for p, quando in self._hid_dopo.items() if adesso < quando}
        falliti: set[str] = set()
        seriali, bluetooth = braille_io.porte_presenti()
        trovati = braille_io.hid_presenti(salta, falliti) + seriali + bluetooth
        for p in falliti:
            self._hid_dopo[p] = adesso + 30.0
        presenti = {t.dove for t in trovati} | set(percorsi())
        self._scartati_prod &= presenti
        adesso = time.monotonic()
        for t in trovati:
            if t.dove in self._scartati_prod or t.dove.upper() in self._escludi or self._ferma.is_set():
                continue
            if t.bluetooth and adesso < self._bt_dopo.get(t.dove, 0.0):
                continue
            moduli = braille_produttori.per(t, moduli_scelti)
            if not moduli:
                if t.bluetooth and not t.nome:
                    self._bt_dopo[t.dove] = adesso + 30.0   # il nome dell'abbinamento non si legge ancora: dopo
                else:
                    self._scartati_prod.add(t.dove)   # non è di nessuna famiglia: non si riapre finché resta attaccato
                continue
            log.info("Possibile barra %s: %s", "/".join(m.NOME for m in moduli), t)
            riprova = False
            for m in moduli:
                try:
                    barra = m.Driver(t, self._gesto, self._persa, self.lampeggia)
                except OSError as e:
                    log.warning("Driver %s su %s: %s", m.NOME, t.dove, e)
                    if e.errno in (_ERRORE_CONDIVISIONE, _ERRORE_ACCESSO):
                        riprova = True   # la tiene un altro lettore: quando la lascia, la si prende
                        if t.dove not in self._occupati:
                            self._occupati.add(t.dove)
                            self._manda(("barra_avviso",
                                         f"La barra braille {t.nome or m.NOME} è usata da un altro programma"))
                    elif "risposta" in str(e):
                        riprova = True   # appena attaccata, o ancora accesa a metà: si riprova qualche volta
                    continue
                except Exception:
                    log.exception("Driver %s su %s non riuscito", m.NOME, t.dove)
                    continue
                if self._tieni(barra):
                    self._tentativi.pop(t.dove, None)
                    return True
            if t.bluetooth:
                # Abbinata ma spenta o lontana: la porta resta, si riprova ogni tanto (aprirla costa secondi).
                self._bt_dopo[t.dove] = time.monotonic() + 30.0
                continue
            n = self._tentativi.get(t.dove, 0) + 1
            if riprova and n < 3 or t.dove in self._occupati:
                self._tentativi[t.dove] = n
            else:
                self._tentativi.pop(t.dove, None)
                self._scartati_prod.add(t.dove)
        return False

    def _tieni(self, barra) -> bool:
        """La barra appena collegata diventa quella di Grillo, se nel frattempo non si è persa e nessuno ha
        fermato la ricerca."""
        with self._blocco:
            persa = id(barra) in self._perse_presto
            self._perse_presto.discard(id(barra))
            if persa or self._ferma.is_set():
                tieni = False
            else:
                self.barra, tieni = barra, True
        if not tieni:
            barra.chiudi()
            return False
        self._manda(("barra", barra))
        return True

    def _gesto(self, g: Gesto) -> None:
        self._manda(("barra_tasti", g, time.perf_counter()))

    def _persa(self, barra) -> None:
        with self._blocco:
            if barra is not self.barra:
                # Ancora in collegamento (o già sostituita): la ricerca la scarta appena finisce di collegarla.
                self._perse_presto.add(id(barra))
                return
            self.barra = None
        barra.chiudi()
        log.info("Barra %s scollegata", barra.nome)
        self._manda(("barra", None))
        self._sveglia.set()
