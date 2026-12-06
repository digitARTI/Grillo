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

from ..braille_io import DisplayDriver, HidPort, SerialPort

log = logging.getLogger("grillo.barra")

NAME = "Help Tech"

SPEED = 19200
PARITY = "O"           # serial.PARITY_ODD
WAIT = 0.2           # timeout di NVDA: risposta, lettura e scrittura
CONFIRM_WAIT = 0.4  # quanto si aspetta l'ACK di una riga prima di andare avanti comunque

_FTDI, _GOHUBS, _HT = 0x0403, 0x0921, 0x1FE4

# I convertitori HID-seriale: barre vecchie con un'interfaccia seriale dentro.
CONVERTERS = {(_HT, 0x0003), (_HT, 0x0074), (_HT, 0x0044)}  # adattatore, Braille Star 40, Easy Braille

# I nomi Bluetooth che riconosce NVDA (registerAutomaticDetection): la porta seriale Bluetooth si sceglie da qui.
BLUETOOTH_NAMES = ("Actilino AL", "Active Braille AB", "Active Star AS", "Basic Braille BB", "Basic Braille Plus BP",
                  "Braille Star 40 BS", "Braillino BL", "Braille Wave BW", "Easy Braille EBR", "Activator", "myBraille")
DEVICES = [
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
    *[("hid", v, p) for v, p in sorted(CONVERTERS)],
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
EXTENDED_END = 0x16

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

_BASE_KEYS = {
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
_STATUS = {0x70: "status_routing1", 0x71: "status_routing2", 0x72: "status_routing3", 0x73: "status_routing4"}
_ESC_ENTER = {0x7A: "escape", 0x7B: "return"}
_WAVE = {0x0C: "escape", 0x14: "return", KEY_LEFT_SPACE: "space"}

# Da soli: quello che la mappa dei gesti di NVDA fa con loro, con i nomi comuni di Grillo.
_ALONE = {
    **dict.fromkeys(("left_space", "left_tak_top", "right_tak_top", "b3", "left"), "indietro"),
    **dict.fromkeys(("right_space", "left_tak_bottom", "right_tak_bottom", "b6", "right"), "avanti"),
    "b4": "bilanciere_su", "b5": "bilanciere_giu",
}
# Nelle combinazioni: la tastiera braille.
_PERKINS = {"b4": "punto1", "b3": "punto2", "b2": "punto3", "b5": "punto4", "b6": "punto5", "b7": "punto6",
            "b1": "punto7", "b8": "punto8", "left_space": "spazio_sinistro", "right_space": "spazio_destro",
            "space": "spazio"}


@dataclasses.dataclass(frozen=True)
class Model:
    id: int
    name: str
    cells: int
    keys: dict
    old_value: bool = False         # OldProtocolMixin: celle con 0x01, tasti come byte singoli
    status_cells: int = 0          # StatusCellMixin: quattro celle di stato davanti
    active_split: bool = False    # ActiveSplitMixin
    side_spaces: bool = False  # Easy Braille: left e right fanno da spazio


def _model(id, name, cells, *extra, **options) -> Model:
    keys = dict(_BASE_KEYS)
    for e in extra:
        keys.update(e)
    return Model(id, name, cells, keys, **options)


def _list() -> dict[int, Model]:
    m = [
        _model(0x3A, "Modular Connect 88", 88, _TAK),
        _model(0x36, "Modular Evolution 64", 64, _TAK),
        _model(0x38, "Modular Evolution 88", 88, _TAK),
        _model(0x44, "Easy Braille", 40, old_value=True, side_spaces=True),
        _model(0x54, "Active Braille", 40, _TAK, _JOYSTICK),
        _model(0x55, "Connect Braille", 40, _TAK),
        _model(0x61, "Actilino", 16, _TAK, _JOYSTICK),
        _model(0x64, "Active Star 40", 40, _TAK),
        _model(0x72, "Braillino", 20, _TAK, old_value=True),
        _model(0x05, "Braille Wave", 40, _WAVE, old_value=True),
        *[_model(i, f"Basic Braille {n}", n) for i, n in
          ((0x81, 16), (0x82, 20), (0x83, 32), (0x84, 40), (0x8A, 48), (0x86, 64), (0x87, 80), (0x8B, 160),
           (0x8C, 84))],
        *[_model(i, f"Basic Braille Plus {n}", n, _TAK) for i, n in ((0x93, 32), (0x94, 40))],
        _model(0x74, "Braille Star 40", 40, _TAK),
        _model(0x78, "Braille Star 80", 80, _TAK),
        *[_model(i, f"Modular {n}", n, _TAK, _STATUS, old_value=True, status_cells=4) for i, n in
          ((0x80, 20), (0x89, 40), (0x88, 80))],
        _model(0xA4, "Activator", 40, _TAK, _JOYSTICK, _ESC_ENTER, active_split=True),
        *[_model(i, f"Activator Pro {n}", n, _TAK, _ESC_ENTER, active_split=True) for i, n in
          ((0xA6, 64), (0xA8, 80))],
        *[_model(i, f"myBraille {n}", n, _TAK, _JOYSTICK, _ESC_ENTER, active_split=True) for i, n in
          ((0xB2, 24), (0xB4, 40), (0xB6, 64), (0xB8, 80))],
    ]
    return {x.id: x for x in m}


MODELS = _list()


# --- pacchetti (niente I/O) ---------------------------------------------------------------------

def extended_packet(kind: int, data: bytes = b"", model: int | None = None) -> bytes:
    """0x79, il modello (se si sa già), la lunghezza, il tipo, i dati e 0x16."""
    head = bytes([HT_PKT_EXTENDED]) + (bytes([model]) if model is not None else b"")
    return head + bytes([len(data) + 1, kind]) + bytes(data) + bytes([EXTENDED_END])


def cells_packet_out(model: Model, cells: list[int]) -> bytes:
    """Il pacchetto che mostra le celle (senza il trasporto HID)."""
    data = bytes([0] * model.status_cells + list(cells))
    if model.old_value:
        return bytes([HT_PKT_BRAILLE]) + data
    return extended_packet(HT_EXTPKT_BRAILLE, data, model.id)


def hid_reports(packet: bytes, write_size: int) -> list[bytes]:
    """Un pacchetto in rapporti HID: 0x02, la lunghezza del pezzo, il pezzo e uno zero."""
    lock = max(1, write_size - 3)
    return [bytes([HT_HID_RPT_InData, len(packet[i:i + lock])]) + packet[i:i + lock] + b"\0"
            for i in range(0, len(packet), lock)]


def read_packet(kind: int, read: Callable[[int], bytes], old_value: bool) -> list[tuple]:
    """Un pacchetto della barra, dal byte del tipo; `leggi(n)` dà il resto. Gli eventi:
    ("modello", id, celle o None), ("tasto", codice con il bit 0x80 se lasciato), ("ack",), ("nak",),
    ("celle", n), ("ignora",), ("sconosciuto", byte)."""
    out: list[tuple] = []
    if kind in (HT_PKT_OK, HT_PKT_EXTENDED, HT_PKT_OK_WITH_LENGTH):
        m = read(1)
        if not m:
            return [("sconosciuto", bytes([kind]))]
        cells = None
        if kind == HT_PKT_OK_WITH_LENGTH:
            n = read(1)
            cells = n[0] if n else None
        out.append(("modello", m[0], cells))
    if kind in (HT_PKT_OK, HT_PKT_OK_WITH_LENGTH):
        return out
    if kind == HT_PKT_ACK:
        return [("ack",)]
    if kind == HT_PKT_NAK:
        return [("nak",)]
    if kind == HT_PKT_EXTENDED:
        n = read(1)
        packet = read(n[0]) if n else b""
        end = read(1)
        raw = bytes([kind, out[0][1]]) + n + packet + end
        if not n or len(packet) != n[0] or end != bytes([EXTENDED_END]) or not packet:
            return out + [("sconosciuto", raw)]
        extension = packet[0]
        if extension == HT_EXTPKT_CONFIRMATION:
            conf = packet[1:2]
            out.append(("ack",) if conf == bytes([HT_PKT_ACK]) else ("nak",) if conf == bytes([HT_PKT_NAK])
                       else ("sconosciuto", raw))
        elif extension == HT_EXTPKT_KEY and len(packet) >= 2:
            out.append(("tasto", packet[1]))
        elif extension == HT_EXTPKT_GET_PROTOCOL_PROPERTIES and len(packet) >= 4:
            out.append(("celle", packet[3]))
        elif extension in (HT_EXTPKT_ATC_INFO, HT_EXTPKT_READING_POSITION, HT_EXTPKT_GET_RTC, HT_EXTPKT_GET_FIRMNESS):
            out.append(("ignora",))
        else:
            out.append(("sconosciuto", raw))
        return out
    if old_value and kind & ~KEY_RELEASE_MASK < HT_PKT_EXTENDED:
        return [("tasto", kind)]
    return [("sconosciuto", bytes([kind]))]


def hid_packet(report: bytes) -> tuple[int, Callable[[int], bytes]] | None:
    """Un rapporto d'ingresso dell'HID nativo: il tipo (terzo byte) e il resto da leggere."""
    if len(report) < 3:
        return None
    return report[2], io.BytesIO(report[3:]).read


class ConverterStream:
    """Il convertitore HID-seriale mette uno o due byte del flusso seriale in ogni rapporto (il secondo
    byte è quanti): qui si rimettono insieme e ne escono i pacchetti interi."""

    def __init__(self):
        self._buf = b""

    def add(self, report: bytes) -> list[bytes]:
        if len(report) >= 2:
            self._buf += report[2:2 + report[1]]
        out = []
        while self._buf:
            kind = self._buf[0]
            if kind == HT_PKT_EXTENDED:
                if len(self._buf) < 5:
                    break
                length_byte = self._buf[2] + 4   # 0x79, modello, lunghezza, dati, 0x16
            else:
                # NVDA conta 2 byte solo per OK; OK con la lunghezza ne ha 3.
                length_byte = {HT_PKT_OK: 2, HT_PKT_OK_WITH_LENGTH: 3}.get(kind, 1)
            if len(self._buf) < length_byte:
                break
            out.append(self._buf[:length_byte])
            self._buf = self._buf[length_byte:]
        return out


class Combination:
    """I tasti premuti: la combinazione esce quando se ne lascia il primo, gli altri rilasci si ignorano
    (come _handleInput e _handleKeyRelease di NVDA)."""

    def __init__(self):
        self._down: set[int] = set()
        self._ignore = False

    def key(self, code: int) -> frozenset[int] | None:
        if code & KEY_RELEASE_MASK:
            code ^= KEY_RELEASE_MASK
            out = None
            if not self._ignore and self._down:
                out = frozenset(self._down)
                self._ignore = True
            self._down.discard(code)
            return out
        self._ignore = False
        self._down.add(code)
        return None


def names(model: Model, keys: frozenset[int]) -> tuple[set[str], list[int]]:
    """I nomi di Grillo e le celle (da 0) di una combinazione."""
    cells = sorted(k - KEY_ROUTING for k in keys if KEY_ROUTING <= k < KEY_ROUTING + model.cells)
    others = [k for k in keys if not KEY_ROUTING <= k < KEY_ROUTING + model.cells]
    vendor = []
    for k in others:
        n = model.keys.get(k)
        if n is None:
            log.debug("Help Tech %s: tasto sconosciuto 0x%02X", model.name, k)
            n = f"tasto_{k:02x}"
        vendor.append(n)
    if len(vendor) == 1 and not cells and vendor[0] in _ALONE:
        return {_ALONE[vendor[0]]}, []
    out = set()
    for n in vendor:
        if model.side_spaces and n in ("left", "right"):
            out.add("spazio_sinistro" if n == "left" else "spazio_destro")
        else:
            out.add(_PERKINS.get(n, n))
    return out, cells


# --- il driver ----------------------------------------------------------------------------------

class Driver(DisplayDriver):
    def __init__(self, found_item, on_gesture, on_lost, blinks: bool = True):
        super().__init__(on_gesture, on_lost, blinks)
        self._model: Model | None = None
        self._cells = 0
        self._unknown: int | None = None
        self._combination = Combination()
        self._confirm_asked = threading.Event()
        self._convert = None
        self._hid = found_item.kind == "hid"
        self._converter = self._hid and (found_item.vid, found_item.pid) in CONVERTERS
        self._stream = ConverterStream()
        if self._converter:
            port = HidPort(found_item.where, self._receive_converter, self._lost)
        elif self._hid:
            port = HidPort(found_item.where, self._receive_hid, self._lost)
        else:
            port = SerialPort(found_item.where, self._receive_serial, self._lost, speed=SPEED,
                                 parity=PARITY, wait=WAIT, write_wait=WAIT)
        self._convert = port
        try:
            if self._converter:
                # Apre il canale seriale del convertitore.
                port.write(bytes([HT_HID_RPT_InCommand, HT_HID_CMD_FlushBuffers]))
            self._send_packet(bytes([HT_PKT_RESET]))
            for _ in range(3):
                port.wait_for(WAIT)
                if self._cells and self._model:
                    break
            if not (self._cells and self._model):
                if self._unknown is not None:
                    raise OSError(f"model 0x{self._unknown:02X} not supported")
                raise OSError("no response")
            if not self._model.old_value:
                self._send_packet(extended_packet(HT_EXTPKT_GET_PROTOCOL_PROPERTIES, b"", self._model.id))
                port.wait_for(WAIT)
            if self._model.active_split:
                self._send_packet(extended_packet(HT_EXTPKT_NO_RECONNECT, b"", self._model.id))
        except Exception:
            port.close()
            raise
        self.name = f"Help Tech {self._model.name}"
        self.cells = self._cells
        log.info("Help Tech: trovata %s (modello 0x%02X, %d celle) su %s %s", self._model.name,
                 self._model.id, self.cells, found_item.kind, found_item.where)
        self._start()

    # scrittura

    def _send_packet(self, packet: bytes) -> None:
        if self._hid:
            for r in hid_reports(packet, self._convert.write_size):
                self._convert.write(r)
        else:
            self._convert.write(packet)

    def _send(self, cells: list[int]) -> None:
        self._confirm_asked.clear()
        self._send_packet(cells_packet_out(self._model, cells))
        self._confirm_asked.wait(CONFIRM_WAIT)

    def _turn_off(self) -> None:
        # Come NVDA: una pausa prima e dopo la chiusura, o certe barre non si ricollegano.
        time.sleep(WAIT)
        self._convert.close()
        time.sleep(WAIT)

    # lettura

    def _receive_serial(self, b: bytes) -> None:
        port = self._convert
        if port is None:
            return
        self._packet(b[0], port.read)

    def _receive_hid(self, report: bytes) -> None:
        p = hid_packet(report)
        if p is None:
            log.debug("Help Tech: rapporto corto %s", report.hex())
            return
        self._packet(*p)

    def _receive_converter(self, report: bytes) -> None:
        for p in self._stream.add(report):
            self._packet(p[0], io.BytesIO(p[1:]).read)

    def _packet(self, kind: int, read: Callable[[int], bytes]) -> None:
        old_value = self._model is not None and self._model.old_value
        for ev in read_packet(kind, read, old_value):
            self._event(ev)

    def _event(self, ev: tuple) -> None:
        kind = ev[0]
        if kind == "modello":
            _, id, cells = ev
            if self._model is None:
                m = MODELS.get(id)
                if m is None:
                    log.warning("Help Tech: modello 0x%02X sconosciuto", id)
                    self._unknown = id
                    return
                self._model = m
                self._cells = cells or m.cells
            elif id != self._model.id:
                # Un'altra barra sulla stessa porta: NVDA chiude il driver.
                log.warning("Help Tech: il modello è cambiato (0x%02X invece di 0x%02X)", id, self._model.id)
                self._lost()
        elif kind == "ack":
            self._confirm_asked.set()
        elif kind == "nak":
            log.debug("Help Tech: NAK")
            self._confirm_asked.set()
        elif kind == "celle":
            if ev[1]:
                self._cells = ev[1]
                if self.cells and self.cells != ev[1]:
                    log.info("Help Tech: ora %d celle", ev[1])
                    self.cells = ev[1]
                    self.redraw()
        elif kind == "tasto":
            if self._model is None:
                return
            keys = self._combination.key(ev[1])
            if keys:
                n, cells = names(self._model, keys)
                self._gesture(n, cells)
        elif kind == "sconosciuto":
            log.debug("Help Tech: pacchetto sconosciuto %s", ev[1].hex())
