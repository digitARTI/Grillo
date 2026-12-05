# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
# Portato da brailleDisplayDrivers/handyTech.py di NVDA (GPL-2.0-or-later), che porta questa nota:
# Copyright (C) 2008-2026 NV Access Limited, Bram Duvigneau, Babbage B.V.,
# Felix Grützmacher (Handy Tech Elektronik GmbH), Leonard de Ruijter, Bill Dengler
"""Le barre Help Tech (prima Handy Tech): Active Braille, Actilino, Active Star, Basic Braille (Plus),
Braille Star, Modular (Evolution, Connect), Activator (Pro), myBraille, Connect Braille e le vecchie
Easy Braille, Braillino e Braille Wave.

Tre modi di collegarsi, come in NVDA:
- seriale (anche USB con i chip FTDI o GoHubs): 19200 baud, parità dispari;
- HID nativo (le barre nuove): ogni pacchetto del protocollo va in rapporti 0x02 «lunghezza, dati, 0»;
- HID con il convertitore seriale dentro (cavo adattatore, Braille Star 40, Easy Braille): si scrive come
  sull'HID nativo, ma quello che arriva sono pezzetti del flusso seriale da rimettere insieme.

Al collegamento si manda un reset (0xFF): la barra risponde «OK» con il numero del modello, e il modello
dice quante celle ha; le barre col protocollo nuovo dicono anche le celle vere (proprietà del protocollo).
Le celle si mandano in un pacchetto esteso (0x79) o, sulle barre vecchie, con 0x01 e le celle; le Modular
hanno quattro celle di stato davanti, che restano vuote. Ogni scrittura aspetta la conferma (ACK) della
barra, al massimo ATTESA_CONFERMA, come fa NVDA.

I tasti arrivano uno per volta, premuto o lasciato (bit 0x80): la combinazione parte quando se ne lascia
il primo, come in NVDA. Un tasto da solo che nella mappa di NVDA scorre la barra o cambia riga diventa
«indietro», «avanti», «bilanciere_su» o «bilanciere_giu»; nelle combinazioni i tasti B1-B8 sono i punti
(B4 B3 B2 B5 B6 B7 = punti 1-6, B1 = 7, B8 = 8) e gli spazi sono «spazio_sinistro» e «spazio_destro»; il
joystick ha i nomi comuni; il resto tiene il nome di NVDA in minuscolo («escape», «left_tak_top», «n5»).

Non portati: il Bluetooth (Grillo non cerca ancora le barre per nome Bluetooth), la modalità di
inserimento braille, l'ATC (posizione di lettura), l'ora e la fermezza dei punti, la finestra
«Handy_Tech_Server» con cui il software Help Tech mette a dormire il driver, le impostazioni e la mappa
dei gesti di NVDA. Dell'ActiveSplit si manda solo «niente ricollegamento», perché la barra non si stacchi
quando cambia il numero di celle.
"""

import dataclasses
import io
import logging
import threading
import time
from typing import Callable

from ..braille_io import DriverBarra, PortaHid, PortaSeriale

log = logging.getLogger("grillo.barra")

NOME = "Help Tech"

VELOCITA = 19200
PARITA = "O"           # serial.PARITY_ODD
ATTESA = 0.2           # timeout di NVDA: risposta, lettura e scrittura
ATTESA_CONFERMA = 0.4  # quanto si aspetta l'ACK di una riga prima di andare avanti comunque

_FTDI, _GOHUBS, _HT = 0x0403, 0x0921, 0x1FE4

# I convertitori HID-seriale: barre vecchie con un'interfaccia seriale dentro.
CONVERTITORI = {(_HT, 0x0003), (_HT, 0x0074), (_HT, 0x0044)}  # adattatore, Braille Star 40, Easy Braille

# I nomi Bluetooth che riconosce NVDA (registerAutomaticDetection): la porta seriale Bluetooth si sceglie da qui.
NOMI_BLUETOOTH = ("Actilino AL", "Active Braille AB", "Active Star AS", "Basic Braille BB", "Basic Braille Plus BP",
                  "Braille Star 40 BS", "Braillino BL", "Braille Wave BW", "Easy Braille EBR", "Activator", "myBraille")
DISPOSITIVI = [
    ("seriale", _FTDI, 0x6001),   # chip FTDI
    ("seriale", _GOHUBS, 0x1200), # chip GoHubs
    *[("hid", _HT, pid) for pid in (
        0x0054,  # Active Braille
        0x0055,  # Connect Braille
        0x0061,  # Actilino
        0x0064,  # Active Star 40
        0x0081, 0x0082, 0x0083, 0x0084, 0x008A, 0x0086, 0x0087, 0x008B, 0x008C,  # Basic Braille
        0x0093, 0x0094,  # Basic Braille Plus 32, 40
        0x00A4,  # Activator
        0x00A6, 0x00A8,  # Activator Pro 64, 80
        0x00B2, 0x00B4, 0x00B6, 0x00B8,  # myBraille 24, 40, 64, 80
    )],
    *[("hid", v, p) for v, p in sorted(CONVERTITORI)],
]

# --- protocollo --------------------------------------------------------------------------------

HT_PKT_BRAILLE = 0x01
HT_PKT_EXTENDED = 0x79
HT_PKT_NAK = 0x7D
HT_PKT_ACK = 0x7E
HT_PKT_OK = 0xFE
HT_PKT_OK_WITH_LENGTH = 0xFD
HT_PKT_RESET = 0xFF
HT_EXTPKT_BRAILLE = HT_PKT_BRAILLE
HT_EXTPKT_KEY = 0x04
HT_EXTPKT_CONFIRMATION = 0x07
HT_EXTPKT_GET_RTC = 0x45
HT_EXTPKT_ATC_INFO = 0x52
HT_EXTPKT_READING_POSITION = 0x55
HT_EXTPKT_GET_FIRMNESS = 0x61
HT_EXTPKT_GET_PROTOCOL_PROPERTIES = 0xC1
HT_EXTPKT_NO_RECONNECT = 0xAE
FINE_ESTESO = 0x16

HT_HID_RPT_OutData = 0x01     # dati dalla barra
HT_HID_RPT_InData = 0x02      # dati verso la barra
HT_HID_RPT_InCommand = 0xFB   # comando al firmware USB-HID
HT_HID_CMD_FlushBuffers = 0x01

# I tasti
KEY_B1, KEY_B2, KEY_B3, KEY_B4 = 0x03, 0x07, 0x0B, 0x0F
KEY_B5, KEY_B6, KEY_B7, KEY_B8 = 0x13, 0x17, 0x1B, 0x1F
KEY_LEFT, KEY_RIGHT = 0x04, 0x08
KEY_LEFT_SPACE, KEY_RIGHT_SPACE = 0x10, 0x18
KEY_ROUTING = 0x20
KEY_RELEASE_MASK = 0x80

_TASTI_BASE = {
    # i tasti di scrittura, da sinistra a destra
    KEY_B1: "b1", KEY_B2: "b2", KEY_B3: "b3", KEY_B4: "b4",
    KEY_B5: "b5", KEY_B6: "b6", KEY_B7: "b7", KEY_B8: "b8",
    KEY_LEFT_SPACE: "left_space", KEY_RIGHT_SPACE: "right_space",
    KEY_LEFT: "left", KEY_RIGHT: "right",  # Easy Braille e Braille Wave
    # il tastierino delle Modular e della Braille Star 80
    0x01: "b12", 0x09: "b13", 0x05: "n0", 0x0D: "b14", 0x11: "b11", 0x15: "n1", 0x19: "n2", 0x1D: "n3",
    0x02: "b10", 0x06: "n4", 0x0A: "n5", 0x0E: "n6", 0x12: "b9", 0x16: "n7", 0x1A: "n8", 0x1E: "n9",
}
_TAK = {0x0C: "left_tak_top", 0x14: "left_tak_bottom", 0x04: "right_tak_top", 0x08: "right_tak_bottom"}
_JOYSTICK = {0x74: "joystick_sinistra", 0x75: "joystick_destra", 0x76: "joystick_su", 0x77: "joystick_giu",
             0x78: "joystick_centro"}
_STATO = {0x70: "status_routing1", 0x71: "status_routing2", 0x72: "status_routing3", 0x73: "status_routing4"}
_ESC_INVIO = {0x7A: "escape", 0x7B: "return"}
_WAVE = {0x0C: "escape", 0x14: "return", KEY_LEFT_SPACE: "space"}

# Da soli: quello che la mappa dei gesti di NVDA fa con loro, con i nomi comuni di Grillo.
_DA_SOLI = {
    **dict.fromkeys(("left_space", "left_tak_top", "right_tak_top", "b3", "left"), "indietro"),
    **dict.fromkeys(("right_space", "left_tak_bottom", "right_tak_bottom", "b6", "right"), "avanti"),
    "b4": "bilanciere_su", "b5": "bilanciere_giu",
}
# Nelle combinazioni: la tastiera braille.
_PERKINS = {"b4": "punto1", "b3": "punto2", "b2": "punto3", "b5": "punto4", "b6": "punto5", "b7": "punto6",
            "b1": "punto7", "b8": "punto8", "left_space": "spazio_sinistro", "right_space": "spazio_destro",
            "space": "spazio"}


@dataclasses.dataclass(frozen=True)
class Modello:
    id: int
    nome: str
    celle: int
    tasti: dict
    vecchio: bool = False         # OldProtocolMixin: celle con 0x01, tasti come byte singoli
    celle_stato: int = 0          # StatusCellMixin: quattro celle di stato davanti
    active_split: bool = False    # ActiveSplitMixin
    spazi_laterali: bool = False  # Easy Braille: left e right fanno da spazio


def _modello(id, nome, celle, *extra, **opzioni) -> Modello:
    tasti = dict(_TASTI_BASE)
    for e in extra:
        tasti.update(e)
    return Modello(id, nome, celle, tasti, **opzioni)


def _elenco() -> dict[int, Modello]:
    m = [
        _modello(0x3A, "Modular Connect 88", 88, _TAK),
        _modello(0x36, "Modular Evolution 64", 64, _TAK),
        _modello(0x38, "Modular Evolution 88", 88, _TAK),
        _modello(0x44, "Easy Braille", 40, vecchio=True, spazi_laterali=True),
        _modello(0x54, "Active Braille", 40, _TAK, _JOYSTICK),
        _modello(0x55, "Connect Braille", 40, _TAK),
        _modello(0x61, "Actilino", 16, _TAK, _JOYSTICK),
        _modello(0x64, "Active Star 40", 40, _TAK),
        _modello(0x72, "Braillino", 20, _TAK, vecchio=True),
        _modello(0x05, "Braille Wave", 40, _WAVE, vecchio=True),
        *[_modello(i, f"Basic Braille {n}", n) for i, n in
          ((0x81, 16), (0x82, 20), (0x83, 32), (0x84, 40), (0x8A, 48), (0x86, 64), (0x87, 80), (0x8B, 160),
           (0x8C, 84))],
        *[_modello(i, f"Basic Braille Plus {n}", n, _TAK) for i, n in ((0x93, 32), (0x94, 40))],
        _modello(0x74, "Braille Star 40", 40, _TAK),
        _modello(0x78, "Braille Star 80", 80, _TAK),
        *[_modello(i, f"Modular {n}", n, _TAK, _STATO, vecchio=True, celle_stato=4) for i, n in
          ((0x80, 20), (0x89, 40), (0x88, 80))],
        _modello(0xA4, "Activator", 40, _TAK, _JOYSTICK, _ESC_INVIO, active_split=True),
        *[_modello(i, f"Activator Pro {n}", n, _TAK, _ESC_INVIO, active_split=True) for i, n in
          ((0xA6, 64), (0xA8, 80))],
        *[_modello(i, f"myBraille {n}", n, _TAK, _JOYSTICK, _ESC_INVIO, active_split=True) for i, n in
          ((0xB2, 24), (0xB4, 40), (0xB6, 64), (0xB8, 80))],
    ]
    return {x.id: x for x in m}


MODELLI = _elenco()


# --- pacchetti (niente I/O) ---------------------------------------------------------------------

def pacchetto_esteso(tipo: int, dati: bytes = b"", modello: int | None = None) -> bytes:
    """0x79, il modello (se si sa già), la lunghezza, il tipo, i dati e 0x16."""
    testa = bytes([HT_PKT_EXTENDED]) + (bytes([modello]) if modello is not None else b"")
    return testa + bytes([len(dati) + 1, tipo]) + bytes(dati) + bytes([FINE_ESTESO])


def pacchetto_celle(modello: Modello, celle: list[int]) -> bytes:
    """Il pacchetto che mostra le celle (senza il trasporto HID)."""
    dati = bytes([0] * modello.celle_stato + list(celle))
    if modello.vecchio:
        return bytes([HT_PKT_BRAILLE]) + dati
    return pacchetto_esteso(HT_EXTPKT_BRAILLE, dati, modello.id)


def rapporti_hid(pacchetto: bytes, dim_scrittura: int) -> list[bytes]:
    """Un pacchetto in rapporti HID: 0x02, la lunghezza del pezzo, il pezzo e uno zero."""
    blocco = max(1, dim_scrittura - 3)
    return [bytes([HT_HID_RPT_InData, len(pacchetto[i:i + blocco])]) + pacchetto[i:i + blocco] + b"\0"
            for i in range(0, len(pacchetto), blocco)]


def leggi_pacchetto(tipo: int, leggi: Callable[[int], bytes], vecchio: bool) -> list[tuple]:
    """Un pacchetto della barra, dal byte del tipo; `leggi(n)` dà il resto. Gli eventi:
    ("modello", id, celle o None), ("tasto", codice con il bit 0x80 se lasciato), ("ack",), ("nak",),
    ("celle", n), ("ignora",), ("sconosciuto", byte)."""
    out: list[tuple] = []
    if tipo in (HT_PKT_OK, HT_PKT_EXTENDED, HT_PKT_OK_WITH_LENGTH):
        m = leggi(1)
        if not m:
            return [("sconosciuto", bytes([tipo]))]
        celle = None
        if tipo == HT_PKT_OK_WITH_LENGTH:
            n = leggi(1)
            celle = n[0] if n else None
        out.append(("modello", m[0], celle))
    if tipo in (HT_PKT_OK, HT_PKT_OK_WITH_LENGTH):
        return out
    if tipo == HT_PKT_ACK:
        return [("ack",)]
    if tipo == HT_PKT_NAK:
        return [("nak",)]
    if tipo == HT_PKT_EXTENDED:
        n = leggi(1)
        pacchetto = leggi(n[0]) if n else b""
        fine = leggi(1)
        grezzo = bytes([tipo, out[0][1]]) + n + pacchetto + fine
        if not n or len(pacchetto) != n[0] or fine != bytes([FINE_ESTESO]) or not pacchetto:
            return out + [("sconosciuto", grezzo)]
        est = pacchetto[0]
        if est == HT_EXTPKT_CONFIRMATION:
            conf = pacchetto[1:2]
            out.append(("ack",) if conf == bytes([HT_PKT_ACK]) else ("nak",) if conf == bytes([HT_PKT_NAK])
                       else ("sconosciuto", grezzo))
        elif est == HT_EXTPKT_KEY and len(pacchetto) >= 2:
            out.append(("tasto", pacchetto[1]))
        elif est == HT_EXTPKT_GET_PROTOCOL_PROPERTIES and len(pacchetto) >= 4:
            out.append(("celle", pacchetto[3]))
        elif est in (HT_EXTPKT_ATC_INFO, HT_EXTPKT_READING_POSITION, HT_EXTPKT_GET_RTC, HT_EXTPKT_GET_FIRMNESS):
            out.append(("ignora",))
        else:
            out.append(("sconosciuto", grezzo))
        return out
    if vecchio and tipo & ~KEY_RELEASE_MASK < HT_PKT_EXTENDED:
        return [("tasto", tipo)]
    return [("sconosciuto", bytes([tipo]))]


def pacchetto_hid(rapporto: bytes) -> tuple[int, Callable[[int], bytes]] | None:
    """Un rapporto d'ingresso dell'HID nativo: il tipo (terzo byte) e il resto da leggere."""
    if len(rapporto) < 3:
        return None
    return rapporto[2], io.BytesIO(rapporto[3:]).read


class FlussoConvertitore:
    """Il convertitore HID-seriale mette uno o due byte del flusso seriale in ogni rapporto (il secondo
    byte è quanti): qui si rimettono insieme e ne escono i pacchetti interi."""

    def __init__(self):
        self._buf = b""

    def aggiungi(self, rapporto: bytes) -> list[bytes]:
        if len(rapporto) >= 2:
            self._buf += rapporto[2:2 + rapporto[1]]
        out = []
        while self._buf:
            tipo = self._buf[0]
            if tipo == HT_PKT_EXTENDED:
                if len(self._buf) < 5:
                    break
                lung = self._buf[2] + 4   # 0x79, modello, lunghezza, dati, 0x16
            else:
                # NVDA conta 2 byte solo per OK; OK con la lunghezza ne ha 3.
                lung = {HT_PKT_OK: 2, HT_PKT_OK_WITH_LENGTH: 3}.get(tipo, 1)
            if len(self._buf) < lung:
                break
            out.append(self._buf[:lung])
            self._buf = self._buf[lung:]
        return out


class Combinazione:
    """I tasti premuti: la combinazione esce quando se ne lascia il primo, gli altri rilasci si ignorano
    (come _handleInput e _handleKeyRelease di NVDA)."""

    def __init__(self):
        self._giu: set[int] = set()
        self._ignora = False

    def tasto(self, codice: int) -> frozenset[int] | None:
        if codice & KEY_RELEASE_MASK:
            codice ^= KEY_RELEASE_MASK
            out = None
            if not self._ignora and self._giu:
                out = frozenset(self._giu)
                self._ignora = True
            self._giu.discard(codice)
            return out
        self._ignora = False
        self._giu.add(codice)
        return None


def nomi(modello: Modello, tasti: frozenset[int]) -> tuple[set[str], list[int]]:
    """I nomi di Grillo e le celle (da 0) di una combinazione."""
    celle = sorted(k - KEY_ROUTING for k in tasti if KEY_ROUTING <= k < KEY_ROUTING + modello.celle)
    altri = [k for k in tasti if not KEY_ROUTING <= k < KEY_ROUTING + modello.celle]
    vendor = []
    for k in altri:
        n = modello.tasti.get(k)
        if n is None:
            log.debug("Help Tech %s: tasto sconosciuto 0x%02X", modello.nome, k)
            n = f"tasto_{k:02x}"
        vendor.append(n)
    if len(vendor) == 1 and not celle and vendor[0] in _DA_SOLI:
        return {_DA_SOLI[vendor[0]]}, []
    out = set()
    for n in vendor:
        if modello.spazi_laterali and n in ("left", "right"):
            out.add("spazio_sinistro" if n == "left" else "spazio_destro")
        else:
            out.add(_PERKINS.get(n, n))
    return out, celle


# --- il driver ----------------------------------------------------------------------------------

class Driver(DriverBarra):
    def __init__(self, trovato, su_gesto, su_persa, lampeggia: bool = True):
        super().__init__(su_gesto, su_persa, lampeggia)
        self._modello: Modello | None = None
        self._celle = 0
        self._sconosciuto: int | None = None
        self._combinazione = Combinazione()
        self._conferma = threading.Event()
        self._porta = None
        self._hid = trovato.tipo == "hid"
        self._convertitore = self._hid and (trovato.vid, trovato.pid) in CONVERTITORI
        self._flusso = FlussoConvertitore()
        if self._convertitore:
            porta = PortaHid(trovato.dove, self._ricevi_convertitore, self._persa)
        elif self._hid:
            porta = PortaHid(trovato.dove, self._ricevi_hid, self._persa)
        else:
            porta = PortaSeriale(trovato.dove, self._ricevi_seriale, self._persa, velocita=VELOCITA,
                                 parita=PARITA, attesa=ATTESA, attesa_scrittura=ATTESA)
        self._porta = porta
        try:
            if self._convertitore:
                # Apre il canale seriale del convertitore.
                porta.scrivi(bytes([HT_HID_RPT_InCommand, HT_HID_CMD_FlushBuffers]))
            self._manda_pacchetto(bytes([HT_PKT_RESET]))
            for _ in range(3):
                porta.aspetta(ATTESA)
                if self._celle and self._modello:
                    break
            if not (self._celle and self._modello):
                if self._sconosciuto is not None:
                    raise OSError(f"modello 0x{self._sconosciuto:02X} non supportato")
                raise OSError("nessuna risposta")
            if not self._modello.vecchio:
                self._manda_pacchetto(pacchetto_esteso(HT_EXTPKT_GET_PROTOCOL_PROPERTIES, b"", self._modello.id))
                porta.aspetta(ATTESA)
            if self._modello.active_split:
                self._manda_pacchetto(pacchetto_esteso(HT_EXTPKT_NO_RECONNECT, b"", self._modello.id))
        except Exception:
            porta.chiudi()
            raise
        self.nome = f"Help Tech {self._modello.nome}"
        self.celle = self._celle
        log.info("Help Tech: trovata %s (modello 0x%02X, %d celle) su %s %s", self._modello.nome,
                 self._modello.id, self.celle, trovato.tipo, trovato.dove)
        self._parti()

    # scrittura

    def _manda_pacchetto(self, pacchetto: bytes) -> None:
        if self._hid:
            for r in rapporti_hid(pacchetto, self._porta.dim_scrittura):
                self._porta.scrivi(r)
        else:
            self._porta.scrivi(pacchetto)

    def _manda(self, celle: list[int]) -> None:
        self._conferma.clear()
        self._manda_pacchetto(pacchetto_celle(self._modello, celle))
        self._conferma.wait(ATTESA_CONFERMA)

    def _spegni(self) -> None:
        # Come NVDA: una pausa prima e dopo la chiusura, o certe barre non si ricollegano.
        time.sleep(ATTESA)
        self._porta.chiudi()
        time.sleep(ATTESA)

    # lettura

    def _ricevi_seriale(self, b: bytes) -> None:
        porta = self._porta
        if porta is None:
            return
        self._pacchetto(b[0], porta.leggi)

    def _ricevi_hid(self, rapporto: bytes) -> None:
        p = pacchetto_hid(rapporto)
        if p is None:
            log.debug("Help Tech: rapporto corto %s", rapporto.hex())
            return
        self._pacchetto(*p)

    def _ricevi_convertitore(self, rapporto: bytes) -> None:
        for p in self._flusso.aggiungi(rapporto):
            self._pacchetto(p[0], io.BytesIO(p[1:]).read)

    def _pacchetto(self, tipo: int, leggi: Callable[[int], bytes]) -> None:
        vecchio = self._modello is not None and self._modello.vecchio
        for ev in leggi_pacchetto(tipo, leggi, vecchio):
            self._evento(ev)

    def _evento(self, ev: tuple) -> None:
        genere = ev[0]
        if genere == "modello":
            _, id, celle = ev
            if self._modello is None:
                m = MODELLI.get(id)
                if m is None:
                    log.warning("Help Tech: modello 0x%02X sconosciuto", id)
                    self._sconosciuto = id
                    return
                self._modello = m
                self._celle = celle or m.celle
            elif id != self._modello.id:
                # Un'altra barra sulla stessa porta: NVDA chiude il driver.
                log.warning("Help Tech: il modello è cambiato (0x%02X invece di 0x%02X)", id, self._modello.id)
                self._persa()
        elif genere == "ack":
            self._conferma.set()
        elif genere == "nak":
            log.debug("Help Tech: NAK")
            self._conferma.set()
        elif genere == "celle":
            if ev[1]:
                self._celle = ev[1]
                if self.celle and self.celle != ev[1]:
                    log.info("Help Tech: ora %d celle", ev[1])
                    self.celle = ev[1]
                    self.ridisegna()
        elif genere == "tasto":
            if self._modello is None:
                return
            tasti = self._combinazione.tasto(ev[1])
            if tasti:
                n, celle = nomi(self._modello, tasti)
                self._gesto(n, celle)
        elif genere == "sconosciuto":
            log.debug("Help Tech: pacchetto sconosciuto %s", ev[1].hex())
