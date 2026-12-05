# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""La base comune dei driver delle barre braille con protocollo del produttore (braille_produttori/).

Tre pezzi, con le stesse idee di hwIo di NVDA perché i driver si possano portare da lì:

- `PortaHid`: un dispositivo HID aperto in condivisione. `ricevi(rapporto)` arriva da un thread di lettura
  con ogni rapporto d'ingresso intero (il primo byte è il numero del rapporto); `scrivi(dati)` riempie di
  zeri fino alla lunghezza del rapporto d'uscita (`dim_scrittura`) e lo manda; `leggi_feature`,
  `imposta_feature`, `imposta_rapporto_uscita` come HidD_*.
- `PortaSeriale`: una porta seriale (USB, o Bluetooth che Windows fa vedere come COM) con pyserial.
  `ricevi(byte)` arriva con un byte alla volta, e dentro `ricevi` si può chiamare `leggi(n)` per il resto
  del pacchetto, come in NVDA.
- `DriverBarra`: quello che il lettore vede (`nome`, `celle`, `scrivi(celle, cursore)`, `chiudi()`,
  `lampeggia`), con il thread di scrittura che tiene solo l'ultima riga e fa lampeggiare il cursore. Un
  driver implementa `_manda(celle)` e chiama `_gesto(...)` e `_persa()`.

Tutte e due le porte hanno `aspetta(secondi)`: True se nel frattempo è arrivato e si è letto qualcosa
(come waitForRead di NVDA, per le domande al momento del collegamento).
"""

import ctypes
import logging
import re
import threading
from ctypes import wintypes
from typing import Callable

from . import braille_hid as h
from .i18n import _

log = logging.getLogger("grillo.barra")


class _Attesa:
    """Il «qualcosa è arrivato» per aspetta(): si azzera prima di aspettare."""

    def __init__(self):
        self._ev = threading.Event()

    def arrivato(self) -> None:
        self._ev.set()

    def aspetta(self, secondi: float) -> bool:
        ok = self._ev.wait(secondi)
        self._ev.clear()
        return ok


class PortaHid:
    def __init__(self, percorso: str, ricevi: Callable[[bytes], None], persa: Callable[[], None] | None = None):
        hid, __, k32 = h._win()
        self.percorso = percorso
        self._ricevi, self._persa = ricevi, persa
        self._hs, err = h._apri(percorso, h._GENERIC_READ | h._GENERIC_WRITE)
        if self._hs is None:
            raise OSError(err, f"could not open {percorso}")
        self._hl, err = h._apri(percorso, h._GENERIC_READ, h._SOVRAPPOSTO)
        if self._hl is None:
            k32.CloseHandle(self._hs)
            raise OSError(err, f"could not open {percorso} for reading")
        try:
            self._d = h._Descrittore(self._hs)
        except OSError:
            k32.CloseHandle(self._hs)
            k32.CloseHandle(self._hl)
            raise
        c = self._d.caps
        self.dim_lettura, self.dim_scrittura, self.dim_feature = (c.InputReportByteLength, c.OutputReportByteLength,
                                                                  c.FeatureReportByteLength)
        attr = h._HIDD_ATTRIBUTES(Size=ctypes.sizeof(h._HIDD_ATTRIBUTES))
        hid.HidD_GetAttributes(self._hs, ctypes.byref(attr))
        self.vid, self.pid = attr.VendorID, attr.ProductID
        self.prodotto = h._stringa(self._hs, "HidD_GetProductString")
        self._chiusa = False
        self._attesa = _Attesa()
        self._blocco = threading.Lock()
        log.info("HID %04X:%04X «%s» aperto: ingresso %d, uscita %d, feature %d byte", self.vid, self.pid,
                 self.prodotto, self.dim_lettura, self.dim_scrittura, self.dim_feature)
        threading.Thread(target=self._leggi, name="barra-hid-leggi", daemon=True).start()

    def scrivi(self, dati: bytes) -> None:
        __, __, k32 = h._win()
        dati = bytes(dati)
        if self.dim_scrittura and len(dati) < self.dim_scrittura:
            dati = dati + bytes(self.dim_scrittura - len(dati))
        buf = (ctypes.c_ubyte * len(dati)).from_buffer_copy(dati)
        with self._blocco:
            # Come hwIo di NVDA: niente ripiego automatico su HidD_SetOutputReport (un driver che lo vuole
            # chiama imposta_rapporto_uscita). Un rapporto che la barra non conosce dà errore e basta.
            scritti = wintypes.DWORD()
            if not k32.WriteFile(self._hs, buf, len(dati), ctypes.byref(scritti), None):
                raise OSError(ctypes.get_last_error(), "write to the display failed")

    def imposta_rapporto_uscita(self, dati: bytes) -> None:
        dati = bytes(dati).ljust(self.dim_scrittura, b"\0")
        buf = (ctypes.c_ubyte * len(dati)).from_buffer_copy(dati)
        if not h._win()[0].HidD_SetOutputReport(self._hs, buf, len(dati)):
            raise OSError(ctypes.get_last_error(), "HidD_SetOutputReport failed")

    def leggi_feature(self, numero: int | bytes) -> bytes:
        hid = h._win()[0]
        if not hasattr(hid.HidD_GetFeature, "argtypes") or hid.HidD_GetFeature.argtypes is None:
            hid.HidD_GetFeature.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
            hid.HidD_GetFeature.restype = wintypes.BOOLEAN
        buf = (ctypes.c_ubyte * max(1, self.dim_feature))()
        buf[0] = numero[0] if isinstance(numero, (bytes, bytearray)) else numero
        if not hid.HidD_GetFeature(self._hs, buf, len(buf)):
            raise OSError(ctypes.get_last_error(), "HidD_GetFeature failed")
        return bytes(buf)

    def imposta_feature(self, dati: bytes) -> None:
        hid = h._win()[0]
        if not hasattr(hid.HidD_SetFeature, "argtypes") or hid.HidD_SetFeature.argtypes is None:
            hid.HidD_SetFeature.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
            hid.HidD_SetFeature.restype = wintypes.BOOLEAN
        dati = bytes(dati).ljust(self.dim_feature, b"\0")
        buf = (ctypes.c_ubyte * len(dati)).from_buffer_copy(dati)
        if not hid.HidD_SetFeature(self._hs, buf, len(buf)):
            raise OSError(ctypes.get_last_error(), "HidD_SetFeature failed")

    def aspetta(self, secondi: float) -> bool:
        return self._attesa.aspetta(secondi)

    def chiudi(self) -> None:
        self._chiusa = True   # il thread di lettura se ne accorge entro mezzo secondo e chiude tutto

    def _leggi(self) -> None:
        __, __, k32 = h._win()
        n = self.dim_lettura
        evento = k32.CreateEventW(None, True, False, None)
        buf = (ctypes.c_ubyte * max(1, n))()
        letti = wintypes.DWORD()
        try:
            while not self._chiusa and n:
                ov = h._OVERLAPPED(hEvent=evento)
                if not k32.ReadFile(self._hl, buf, n, None, ctypes.byref(ov)):
                    err = ctypes.get_last_error()
                    if err != h._IN_CORSO:
                        self._fine(f"read failed (error {err})")
                        return
                while k32.WaitForSingleObject(evento, 500) == h._ATTESA_SCADUTA:
                    if self._chiusa:
                        k32.CancelIoEx(self._hl, ctypes.byref(ov))
                        k32.GetOverlappedResult(self._hl, ctypes.byref(ov), ctypes.byref(letti), True)
                        return
                if not k32.GetOverlappedResult(self._hl, ctypes.byref(ov), ctypes.byref(letti), False):
                    self._fine(f"read failed (error {ctypes.get_last_error()})")
                    return
                try:
                    self._ricevi(bytes(buf[:letti.value]))
                except Exception:
                    log.exception("Rapporto della barra non gestito: %s", bytes(buf[:letti.value]).hex())
                self._attesa.arrivato()
        finally:
            k32.CloseHandle(evento)
            k32.CloseHandle(self._hl)
            k32.CloseHandle(self._hs)
            self._d.libera()

    def _fine(self, perche: str) -> None:
        if not self._chiusa:
            self._chiusa = True
            log.warning("Barra HID %s: %s", self.percorso, perche)
            if self._persa:
                self._persa()


class PortaSeriale:
    def __init__(self, porta: str, ricevi: Callable[[bytes], None], persa: Callable[[], None] | None = None,
                 velocita: int = 9600, parita: str = "N", attesa: float = 0.2, attesa_scrittura: float | None = None):
        import serial  # pyserial: è già nelle dipendenze

        self.porta = porta
        self._ricevi, self._persa = ricevi, persa
        self._s = serial.Serial(porta, baudrate=velocita, parity=parita, timeout=attesa,
                                write_timeout=attesa_scrittura)
        self._chiusa = False
        self._attesa = _Attesa()
        log.info("Porta %s aperta a %d baud, parità %s", porta, velocita, parita)
        threading.Thread(target=self._leggi, name="barra-seriale-leggi", daemon=True).start()

    def scrivi(self, dati: bytes) -> None:
        self._s.write(bytes(dati))

    def leggi(self, n: int) -> bytes:
        """Dentro ricevi(): il resto di un pacchetto. Meno byte se non arrivano in tempo."""
        return self._s.read(n)

    def aspetta(self, secondi: float) -> bool:
        return self._attesa.aspetta(secondi)

    def chiudi(self) -> None:
        self._chiusa = True
        try:
            self._s.cancel_read()
        except Exception:
            pass

    def _leggi(self) -> None:
        try:
            while not self._chiusa:
                try:
                    b = self._s.read(1)
                except Exception as e:
                    if not self._chiusa:
                        self._chiusa = True
                        log.warning("Porta %s: lettura non riuscita (%s)", self.porta, e)
                        if self._persa:
                            self._persa()
                    return
                if not b:
                    continue
                try:
                    self._ricevi(b)
                except Exception:
                    log.exception("Dati della barra non gestiti (porta %s)", self.porta)
                self._attesa.arrivato()
        finally:
            try:
                self._s.close()
            except Exception:
                pass


class DriverBarra:
    """La parte comune dei driver: scrittura con l'ultima riga e il cursore che lampeggia, gesti, perdita.

    Un driver: nel suo __init__ chiama DriverBarra.__init__, apre la porta, scopre `nome` e `celle`, poi
    chiama `self._parti()`. Implementa `_manda(celle)` (celle già con il cursore) e `_spegni()` (chiude la
    porta). Quando arriva una combinazione di tasti chiama `self._gesto(nomi, celle_instradamento)`."""

    nome = "barra braille"
    celle = 0

    def __init__(self, su_gesto: Callable[[h.Gesto], None], su_persa: Callable[["DriverBarra"], None],
                 lampeggia: bool = True):
        self._su_gesto, self._su_persa = su_gesto, su_persa
        self.lampeggia = lampeggia
        self._riga: tuple[list[int], int | None] | None = None
        self._nuova = threading.Event()
        self._chiuso = False
        self._blocco = threading.Lock()
        self._ultima: list[int] | None = None   # l'ultima riga mandata davvero

    def _parti(self) -> None:
        log.info("Barra %s collegata con il driver %s: %d celle", self.nome, type(self).__module__, self.celle)
        threading.Thread(target=self._scrivi, name="barra-scrivi", daemon=True).start()

    def scrivi(self, celle: list[int], cursore: int | None) -> None:
        self._riga = (list(celle[:self.celle]) + [0] * max(0, self.celle - len(celle)), cursore)
        self._nuova.set()

    def chiudi(self) -> None:
        with self._blocco:
            if self._chiuso:
                return
            self._chiuso = True
        self._nuova.set()
        try:
            self._spegni()
        except Exception:
            log.exception("Chiusura della barra non riuscita")

    def ridisegna(self) -> None:
        """Riscrive la riga anche se è uguale all'ultima: la barra l'ha persa (cambio di modo, celle nuove)."""
        self._ultima = None
        self._nuova.set()

    def _manda(self, celle: list[int]) -> None:
        raise NotImplementedError

    def _spegni(self) -> None:
        raise NotImplementedError

    def _gesto(self, nomi, celle=()) -> None:
        g = h.Gesto(frozenset(nomi), tuple(sorted(celle)))
        try:
            self._su_gesto(g)
        except Exception:
            log.exception("Gesto della barra non gestito")

    def _persa(self) -> None:
        with self._blocco:
            if self._chiuso:
                return
        self._su_persa(self)

    def _scrivi(self) -> None:
        acceso = True
        while not self._chiuso:
            riga = self._riga
            lampeggia = self.lampeggia and riga is not None and riga[1] is not None
            arrivata = self._nuova.wait(h.LAMPEGGIO if lampeggia else None)
            self._nuova.clear()
            if self._chiuso:
                return
            riga = self._riga
            if riga is None:
                continue
            acceso = True if arrivata else (not acceso if lampeggia else True)
            n = self.celle   # può cambiare dopo il collegamento (Help Tech dice le celle vere più tardi)
            celle = h.con_cursore(riga[0][:n] + [0] * max(0, n - len(riga[0])), riga[1], acceso)
            if celle == self._ultima:
                continue
            try:
                self._manda(celle)
                self._ultima = celle
            except Exception as e:
                log.warning("Scrittura sulla barra %s non riuscita: %s", self.nome, e)
                self._persa()
                return


# --- che cosa c'è attaccato -------------------------------------------------------------------

class Trovato:
    """Un dispositivo USB che potrebbe essere una barra: tipo «hid» o «seriale», VID, PID, dove (il percorso
    HID o la porta COM), il nome del prodotto e, per l'HID, la pagina di utilizzo."""

    def __init__(self, tipo: str, vid: int, pid: int, dove: str, nome: str = "", pagina: int = 0):
        self.tipo, self.vid, self.pid, self.dove, self.nome, self.pagina = tipo, vid, pid, dove, nome, pagina
        self.bluetooth = False

    def __repr__(self) -> str:
        return f"{self.tipo} {self.vid:04X}:{self.pid:04X} {self.nome!r} {self.dove}"


def hid_presenti(salta: set[str] | None = None, falliti: set[str] | None = None) -> list[Trovato]:
    """I dispositivi HID, con VID, PID e pagina. Quelli in `salta` non si aprono nemmeno; quelli che non si
    aprono finiscono in `falliti`."""
    hid, __, k32 = h._win()
    out = []
    for p in h.percorsi():
        if salta and p in salta:
            continue
        hd, __ = h._apri(p, 0)
        if hd is None:
            if falliti is not None:
                falliti.add(p)
            continue
        try:
            d = h._Descrittore(hd)
            pagina = d.caps.UsagePage
            d.libera()
        except OSError:
            pagina = 0
        attr = h._HIDD_ATTRIBUTES(Size=ctypes.sizeof(h._HIDD_ATTRIBUTES))
        hid.HidD_GetAttributes(hd, ctypes.byref(attr))
        nome = h._stringa(hd, "HidD_GetProductString")
        k32.CloseHandle(hd)
        out.append(Trovato("hid", attr.VendorID, attr.ProductID, p, nome, pagina))
    return out


def seriali_presenti() -> list[Trovato]:
    """Le porte seriali USB con VID e PID (pyserial). Quelle Bluetooth non hanno VID e PID: non ci sono."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    return [Trovato("seriale", p.vid, p.pid, p.device, p.product or p.description or "")
            for p in list_ports.comports() if p.vid is not None and p.pid is not None]


_INDIRIZZO_BT = re.compile(r"&([0-9A-F]{12})_", re.IGNORECASE)


def nome_bluetooth(indirizzo: str) -> str:
    """Il nome con cui si è presentato un dispositivo Bluetooth abbinato (dal registro, come fa NVDA)."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            rf"SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters\Devices\{indirizzo.lower()}") as k:
            grezzo, __ = winreg.QueryValueEx(k, "Name")
        if isinstance(grezzo, bytes):
            grezzo = grezzo.split(b"\0", 1)[0].decode("utf-8", "replace")
        return str(grezzo).strip()
    except OSError:
        return ""


def indirizzo_bluetooth(hwid: str) -> str | None:
    """L'indirizzo del dispositivo da una porta seriale Bluetooth (BTHENUM\\...&0007800C1234_C...). None per le porte
    in ingresso, che non hanno un dispositivo dall'altra parte (indirizzo tutto zero)."""
    if "BTHENUM" not in (hwid or "").upper():
        return None
    m = _INDIRIZZO_BT.search(hwid)
    if not m or int(m.group(1), 16) == 0:
        return None
    return m.group(1)


def porte_presenti() -> tuple[list[Trovato], list[Trovato]]:
    """Le porte seriali USB (con VID e PID) e quelle Bluetooth (con il nome), chiedendo a Windows una volta sola:
    l'elenco delle porte è lento."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return [], []
    usb, bt = [], []
    for p in list_ports.comports():
        indirizzo = indirizzo_bluetooth(p.hwid)
        if indirizzo:
            t = Trovato("seriale", 0, 0, p.device, nome_bluetooth(indirizzo))
            t.bluetooth = True
            bt.append(t)
        elif p.vid is not None and p.pid is not None:
            usb.append(Trovato("seriale", p.vid, p.pid, p.device, p.product or p.description or ""))
    return usb, bt


def bluetooth_presenti() -> list[Trovato]:
    """Le porte seriali Bluetooth in uscita, con il nome del dispositivo abbinato (VID e PID non ci sono)."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    out = []
    for p in list_ports.comports():
        indirizzo = indirizzo_bluetooth(p.hwid)
        if indirizzo:
            t = Trovato("seriale", 0, 0, p.device, nome_bluetooth(indirizzo))
            t.bluetooth = True
            out.append(t)
    return out


# Barre che Grillo riconosce ma non sa ancora usare: lo si dice appena le si collega, invece di tacere.
NON_SUPPORTATE = {0x0F4E: "Freedom Scientific Focus", 0x0798: "Optelec ALVA"}   # i VID e i modelli


def avviso_non_supportata(vid: int) -> str:
    """Che cosa si dice di una barra riconosciuta ma non supportata (vedi NON_SUPPORTATE)."""
    if vid == 0x0F4E:
        return _("You connected a Freedom Scientific Focus. For now Grillo only uses it if it is a recent "
                 "model set to HID braille")
    return _("You connected an Optelec ALVA. Grillo cannot use it yet")


def usb_presenti() -> list[tuple[int, int]]:
    """VID e PID di tutti i dispositivi USB collegati (anche quelli senza driver, che non sono HID)."""
    __, setup, __ = h._win()
    if not hasattr(setup, "_istanza_pronta"):
        setup.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, wintypes.HWND, ctypes.c_uint32]
        setup.SetupDiEnumDeviceInfo.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
        setup.SetupDiEnumDeviceInfo.restype = wintypes.BOOL
        setup.SetupDiGetDeviceInstanceIdW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p,
                                                      ctypes.c_uint32, ctypes.c_void_p]
        setup.SetupDiGetDeviceInstanceIdW.restype = wintypes.BOOL
        setup._istanza_pronta = True

    class _SP_DEVINFO_DATA(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint32), ("ClassGuid", h._GUID), ("DevInst", ctypes.c_uint32),
                    ("Reserved", ctypes.c_size_t)]

    elenco = setup.SetupDiGetClassDevsW(None, "USB", None, 0x02 | 0x04)   # DIGCF_PRESENT | DIGCF_ALLCLASSES
    if not elenco or elenco == h._INVALIDO:
        return []
    out = []
    try:
        i = 0
        while True:
            info = _SP_DEVINFO_DATA(cbSize=ctypes.sizeof(_SP_DEVINFO_DATA))
            if not setup.SetupDiEnumDeviceInfo(elenco, i, ctypes.byref(info)):
                break
            i += 1
            buf = ctypes.create_unicode_buffer(512)
            if setup.SetupDiGetDeviceInstanceIdW(elenco, ctypes.byref(info), buf, 512, None):
                m = re.search(r"VID_([0-9A-F]{4})&PID_([0-9A-F]{4})", buf.value, re.IGNORECASE)
                if m:
                    out.append((int(m.group(1), 16), int(m.group(2), 16)))
    finally:
        setup.SetupDiDestroyDeviceInfoList(elenco)
    return out
