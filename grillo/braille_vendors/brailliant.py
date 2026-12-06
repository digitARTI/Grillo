# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
# Portato da brailleDisplayDrivers/brailliantB.py di NVDA (GPL-2.0-or-later, qui sotto GPL-3.0-or-later):
# Copyright (C) 2012-2026 NV Access Limited, Babbage B.V., Leonard de Ruijter
"""Le barre HumanWare con il protocollo HumanWare: Brailliant BI 14, BI 32/40/80, BI 20X/40X, BrailleNote
Touch, BrailleOne 20, NLS eReader 20, APH Mantis Q40 e Chameleon 20. SPERIMENTALE: portato da NVDA senza
una barra vera per provarlo.

Due modi di parlare, come in NVDA:
- HID: le celle con un rapporto d'uscita (HR_BRAILLE, modulo 1, posizione 0, lunghezza, celle) mandato con
  HidD_SetOutputReport; i tasti giù in un rapporto d'ingresso (HR_KEYS) con i loro codici fino al primo
  zero; il numero di celle dalla feature HR_CAPS (byte 24) o, se lì è zero, dalla lunghezza del rapporto
  d'uscita meno 4;
- seriale (115200 baud, parità pari): pacchetti ESC, tipo, lunghezza, dati. MSG_INIT chiede chi c'è, la
  risposta MSG_INIT_RESP ha il permesso nel byte 0 e le celle nel byte 2; MSG_KEY_DOWN e MSG_KEY_UP
  portano un tasto alla volta.

Il Bluetooth non c'è: NVDA riconosce quelle barre dal nome Bluetooth o dal produttore HID, e Grillo per ora
trova solo dispositivi USB con VID e PID.

Mantis Q40, Chameleon 20 e Brailliant BI 20X/40X hanno anche (o solo, in modalità OpenBraille) l'interfaccia
HID braille standard (pagina 0x41), che Grillo sa già usare: come NVDA, qui si prende solo la collezione
con la pagina HumanWare (0x93), e le altre si rifiutano perché le prenda il driver HID standard.
"""

import logging
import time

from .. import braille_io

log = logging.getLogger("grillo.barra")

NAME = "HumanWare Brailliant"

VID = 0x1C71

# Gli apparecchi che hanno anche l'HID standard: di questi si prende solo la collezione HumanWare.
HID_HUMANWARE_PAGE = {
    0xC111: "APH Mantis Q40",
    0xC101: "APH Chameleon 20",
    0xC131: "Brailliant BI 40X",
    0xC141: "Brailliant BI 20X",
}
# Gli altri HID (NVDA li prende senza guardare la pagina).
HID_OTHERS = {
    0xC121: "HumanWare BrailleOne 20",
    0xCE01: "NLS eReader 20",
    0xC006: "Brailliant BI 32/40/80",
    0xC022: "Brailliant BI 14",
    0xC00A: "BrailleNote Touch",
    0xC00E: "BrailleNote Touch v2",
}
SERIALS = {
    0xC005: "Brailliant BI 32/40/80",
    0xC021: "Brailliant BI 14",
}
MODELS = {**HID_HUMANWARE_PAGE, **HID_OTHERS}

# I nomi Bluetooth delle porte seriali che riconosce NVDA («Brailliant 80» è un nome intero, non un prefisso,
# ma nessun altro nome comincia così). Le Brailliant via Bluetooth HID passano dall'elenco HID.
BLUETOOTH_NAMES = ("Brailliant B", "Brailliant 80", "BrailleNote Touch")
DEVICES = ([("hid", VID, pid) for pid in HID_HUMANWARE_PAGE]
               + [("hid", VID, pid) for pid in HID_OTHERS]
               + [("seriale", VID, pid) for pid in SERIALS])

# Tempi e parametri della seriale (come in NVDA).
TIMEOUT = 0.2
BAUD_RATE = 115200
PARITY = "E"
WAIT_AFTER_OPEN = 1.0    # la Brailliant può non rispondere se le si parla subito dopo l'apertura
TRIES = 3
WAIT_BETWEEN_TRIES = 0.2

# Seriale
HEADER = b"\x1b"
MSG_INIT = b"\x00"
MSG_INIT_RESP = b"\x01"
MSG_DISPLAY = b"\x02"
MSG_KEY_DOWN = b"\x05"
MSG_KEY_UP = b"\x06"

# HID
HR_CAPS = b"\x01"
HR_KEYS = b"\x04"
HR_BRAILLE = b"\x05"
HR_POWEROFF = b"\x07"
HID_USAGE_PAGE = 0x93
STANDARD_PAGE = 0x41        # l'HID braille standard: lo usa braille_hid
CAPS_CELLS = 24               # il byte della feature HR_CAPS con il numero di celle

# I codici dei tasti, con i nomi di NVDA.
KEY_NAMES = {
    1: "power",  # Brailliant BI 32, 40 e 80.
    # Tastiera braille (tutte tranne la Brailliant 80).
    2: "dot1", 3: "dot2", 4: "dot3", 5: "dot4", 6: "dot5", 7: "dot6", 8: "dot7", 9: "dot8",
    10: "space",
    # Tasti di comando (Brailliant BI 32, 40 e 80).
    11: "c1", 12: "c2", 13: "c3", 14: "c4", 15: "c5", 16: "c6",
    # Tasti per i pollici (tutte).
    17: "up", 18: "left", 19: "right", 20: "down",
    # Joystick (Brailliant BI 14).
    21: "stickUp", 22: "stickDown", 23: "stickLeft", 24: "stickRight", 25: "stickAction",
    # Calibrazione della BrailleNote Touch.
    30: "calibrationOk", 31: "calibrationFail", 32: "calibrationEmpty", 34: "calibrationReset",
}
FIRST_ROUTING_KEY = 80
DOT1_KEY = 2
DOT8_KEY = 9
SPACE_KEY = 10

# I tasti che fanno quello che in Grillo ha un nome comune (braille_hid.NOMI): in NVDA i pollici
# sinistro e destro scorrono indietro e avanti, su e giù vanno alla riga prima e dopo, il joystick
# della BI 14 fa le frecce e Invio.
_COMMON = {
    "left": "indietro", "right": "avanti", "up": "bilanciere_su", "down": "bilanciere_giu",
    # Sulle BI 32/40/80 i tasti di comando fanno lo stesso (come nella mappa di NVDA).
    "c2": "indietro", "c5": "avanti", "c1": "bilanciere_su", "c3": "bilanciere_giu",
    "stickUp": "joystick_su", "stickDown": "joystick_giu", "stickLeft": "joystick_sinistra",
    "stickRight": "joystick_destra", "stickAction": "joystick_centro",
}


def key_name(code: int) -> str | None:
    """Il nome Grillo di un tasto che non è di instradamento; None se il codice non si conosce."""
    if DOT1_KEY <= code <= DOT8_KEY:
        return f"punto{code - DOT1_KEY + 1}"
    if code == SPACE_KEY:
        return "spazio"
    nvda = KEY_NAMES.get(code)
    if nvda is None:
        return None
    return _COMMON.get(nvda, nvda.lower())


def decode(codes) -> tuple[frozenset[str], tuple[int, ...]]:
    """Dai codici dei tasti di una combinazione ai nomi e alle celle (da 0) dei tasti di instradamento."""
    names, cells = set(), []
    for k in codes:
        if k >= FIRST_ROUTING_KEY:
            cells.append(k - FIRST_ROUTING_KEY)
            continue
        n = key_name(k)
        if n is None:
            log.debug("Brailliant: tasto sconosciuto %d", k)
        else:
            names.add(n)
    return frozenset(names), tuple(sorted(cells))


def hid_keys(report: bytes) -> frozenset[int]:
    """I tasti giù in un rapporto HR_KEYS: i codici dopo il numero del rapporto, fino al primo zero."""
    return frozenset(report[1:].split(b"\x00", 1)[0])


def packet(kind: bytes, data: bytes = b"") -> bytes:
    """Un pacchetto seriale: ESC, tipo, lunghezza, dati."""
    data = bytes(data)
    if len(data) > 255:
        raise ValueError("pacchetto troppo lungo")
    return HEADER + bytes(kind) + bytes([len(data)]) + data


def cells_packet_out(cells: list[int]) -> bytes:
    return packet(MSG_DISPLAY, bytes(c & 0xFF for c in cells))


def cells_report(cells: list[int], n: int) -> bytes:
    """Il rapporto d'uscita HID con le celle: id, modulo 1, posizione 0, lunghezza, celle."""
    return HR_BRAILLE + b"\x01\x00" + bytes([n & 0xFF]) + bytes(c & 0xFF for c in cells)


def cells_from_caps(caps: bytes, write_size: int) -> int:
    """Le celle di una barra HID: quelle della feature HR_CAPS, o se lì non ci sono la lunghezza del
    rapporto d'uscita meno 4 (id, modulo, posizione, lunghezza)."""
    if len(caps) > CAPS_CELLS and caps[CAPS_CELLS] > 0:
        return caps[CAPS_CELLS]
    log.debug("Brailliant: HR_CAPS senza numero di celle, uso la lunghezza del rapporto d'uscita")
    return max(0, (write_size or 0) - 4)


def cells_from_init(data: bytes) -> int | None:
    """Le celle dalla risposta seriale MSG_INIT_RESP; None se la barra non permette di comunicare."""
    if len(data) < 3:
        return None
    if data[0] != 0:
        log.debug("Brailliant: la barra dice che la comunicazione non è permessa")
        return None
    return data[2]


def hid_accepted(found_item) -> bool:
    """Come i filtri di NVDA: per gli apparecchi che hanno anche l'HID standard solo la collezione con la
    pagina HumanWare; per gli altri qualunque collezione, tranne quella braille standard."""
    if found_item.pid in HID_HUMANWARE_PAGE:
        return found_item.page == HID_USAGE_PAGE
    # Né la braille standard né tastiera (0x01) o tasti multimediali (0x0C): quelle collezioni Windows non le
    # lascia aprire, e sembrerebbe una barra «usata da un altro programma».
    return found_item.page not in (STANDARD_PAGE, 0x01, 0x0C)


class Combinations:
    """I tasti giù e quando mandare il gesto: al primo rilascio di una combinazione, poi si ignorano gli
    altri rilasci finché non si preme di nuovo (come _handleKeyRelease di NVDA)."""

    def __init__(self):
        self.down: frozenset[int] = frozenset()
        self._ignore = False

    def _release(self) -> frozenset[int] | None:
        if self._ignore or not self.down:
            return None
        self._ignore = True
        return self.down

    def report(self, down: frozenset[int]) -> frozenset[int] | None:
        """HID: lo stato intero dei tasti. Restituisce la combinazione finita, se c'è."""
        out = None
        if len(down) > len(self.down):
            self._ignore = False
        elif len(down) < len(self.down):
            out = self._release()
        self.down = frozenset(down)
        return out

    def pressed(self, k: int) -> None:
        self.down = self.down | {k}
        self._ignore = False

    def released(self, k: int) -> frozenset[int] | None:
        out = self._release()
        self.down = self.down - {k}
        return out


class Driver(braille_io.DisplayDriver):
    def __init__(self, found_item, on_gesture, on_lost, blinks: bool = True):
        super().__init__(on_gesture, on_lost, blinks)
        self._hid = found_item.kind == "hid"
        self._keys = Combinations()
        self._init_cells = 0
        self._convert = None   # il thread di lettura può partire prima che l'apertura torni
        if self._hid and not hid_accepted(found_item):
            raise OSError(f"HID collection with page {found_item.page:#x}: not a HumanWare one")
        if self._hid:
            self._convert = braille_io.HidPort(found_item.where, self._receive_hid, self._lost)
        else:
            self._convert = braille_io.SerialPort(found_item.where, self._receive_serial, self._lost,
                                                  speed=BAUD_RATE, parity=PARITY, wait=TIMEOUT,
                                                  write_wait=TIMEOUT)
        cells = 0
        try:
            time.sleep(WAIT_AFTER_OPEN)
            for attempt in range(TRIES):
                if attempt:
                    time.sleep(WAIT_BETWEEN_TRIES)
                cells = self._try()
                if cells:
                    break
        except Exception:
            self._convert.close()
            raise
        if not cells:
            self._convert.close()
            raise OSError("no response")
        self.cells = cells
        self.name = MODELS.get(found_item.pid) or SERIALS.get(found_item.pid) or found_item.name or NAME
        log.info("Brailliant: %s, %d celle (%s su %s)", self.name, cells, found_item.kind, found_item.where)
        self._start()

    def _try(self) -> int:
        if self._hid:
            try:
                caps = self._convert.read_feature(HR_CAPS[0])
            except OSError as e:
                log.debug("Brailliant: HR_CAPS non riuscita: %s", e)
                return 0
            return cells_from_caps(caps, getattr(self._convert, "write_size", 0))
        self._convert.write(packet(MSG_INIT))
        self._convert.wait_for(TIMEOUT)
        return self._init_cells

    # --- scrittura ---

    def _send(self, cells: list[int]) -> None:
        if self._hid:
            # Le HID HumanWare vogliono HidD_SetOutputReport: con WriteFile si bloccano o non ricevono.
            self._convert.set_output_report(cells_report(cells, self.cells))
        else:
            self._convert.write(cells_packet_out(cells))

    def _turn_off(self) -> None:
        self._convert.close()

    # --- lettura ---

    def _receive_serial(self, b: bytes) -> None:
        if b != HEADER:
            log.debug("Brailliant: byte ignorato prima dell'inizio di un pacchetto: %r", b)
            return
        kind = self._convert.read(1)
        length_byte = self._convert.read(1)
        if not kind or not length_byte:
            log.debug("Brailliant: pacchetto tronco")
            return
        data = self._convert.read(length_byte[0]) if length_byte[0] else b""
        self._packet(kind, data)

    def _packet(self, kind: bytes, data: bytes) -> None:
        if kind == MSG_INIT_RESP:
            cells = cells_from_init(data)
            if cells:
                self._init_cells = cells
        elif kind == MSG_KEY_DOWN and data:
            self._keys.pressed(data[0])
        elif kind == MSG_KEY_UP and data:
            self._send_gesture(self._keys.released(data[0]))
        else:
            log.debug("Brailliant: messaggio sconosciuto %r %r", kind, data)

    def _receive_hid(self, report: bytes) -> None:
        rid = report[0:1]
        if rid == HR_KEYS:
            self._send_gesture(self._keys.report(hid_keys(report)))
        elif rid == HR_POWEROFF:
            log.info("Brailliant: la barra si spegne")
        else:
            log.debug("Brailliant: rapporto sconosciuto %s", report.hex())

    def _send_gesture(self, codes) -> None:
        if not codes:
            return
        names, cells = decode(codes)
        self._gesture(names, cells)
