# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
# Portato da brailleDisplayDrivers/eurobraille/ di NVDA (GPL-2.0-or-later), con queste note di copyright:
# Copyright (C) 2017-2023 NV Access Limited, Babbage B.V., Eurobraille
# Copyright (C) 2017-2026 NV Access Limited, Babbage B.V., Eurobraille, Cyrille Bougot, Leonard de Ruijter
"""Le barre Eurobraille (Esys, Esytime, Iris, b.note, b.book) con il protocollo del produttore.

Il protocollo: pacchetti STX, lunghezza (2 byte, big endian, conta sé stessa, il tipo e il sottotipo),
tipo, sottotipo, dati, ETX. Sulla seriale (b.note, b.book) a 9600 baud, parità pari; sull'HID (Esys,
Esytime) il pacchetto si spezza in blocchi lunghi quanto il rapporto d'uscita meno uno, dopo un byte 0 e
riempiti di 0x55. Sull'HID con protocollo 3.0 o più ogni pacchetto mandato ha un numero di frame prima
dell'ETX e la barra risponde con ACK e quel numero.

Come in NVDA: al collegamento si chiedono le informazioni di sistema (tipo, celle, protocollo) e si
spengono i pacchetti di visualizzazione. I tasti di comando delle Esys, Esytime, b.note e b.book fanno un
gesto quando si lasciano (con tutti quelli tenuti insieme); quelli delle Iris, la tastiera braille e gli
instradamenti fanno il gesto con il pacchetto stesso.

Lasciati fuori rispetto a NVDA: il Bluetooth (le Esys Bluetooth si vedono come porte COM senza VID e PID,
che Grillo per ora non cerca), la simulazione della tastiera HID (attivarla/disattivarla), le impostazioni,
l'inserimento braille e le mappe dei gesti di inputCore: qui i tasti diventano nomi comuni di braille_hid
dove fanno la stessa cosa, gli altri hanno il nome del produttore in minuscolo.
"""

import logging
import re
import threading
import time

from .. import braille_io as io

log = logging.getLogger("grillo.barra")

NOME = "Eurobraille"

# registerAutomaticDetection di NVDA: HID per Esys/Esytime, seriale (USB CDC) per b.note e b.book.
_HID_PID = (0x1122, 0x1123, 0x1124, 0x1125, 0x1126, 0x1127, 0x1128, 0x1129, 0x112A, 0x112B, 0x112C,
            0x112D, 0x112E, 0x112F, 0x1130, 0x1131, 0x1132)
# Il nome Bluetooth che riconosce NVDA: la porta seriale Bluetooth si sceglie da qui.
NOMI_BLUETOOTH = ("Esys",)
DISPOSITIVI = ([("hid", 0xC251, pid) for pid in _HID_PID]
               + [("seriale", 0x28AC, pid) for pid in (0x0012, 0x0013, 0x0020, 0x0021)])

# --- costanti del protocollo (nomi di NVDA, constants.py) -------------------------------------------

BAUD_RATE = 9600
TIMEOUT = 0.2

STX = b"\x02"
ETX = b"\x03"
ACK = b"\x06"
EB_SYSTEM = b"S"
EB_MODE = b"R"
EB_KEY = b"K"
EB_BRAILLE_DISPLAY = b"B"
EB_KEY_INTERACTIVE = b"I"
EB_KEY_INTERACTIVE_SINGLE_CLICK = b"\x01"
EB_KEY_INTERACTIVE_REPETITION = b"\x02"
EB_KEY_INTERACTIVE_DOUBLE_CLICK = b"\x03"
EB_KEY_BRAILLE = b"B"
EB_KEY_COMMAND = b"C"
EB_KEY_QWERTY = b"Z"
EB_KEY_USB_HID_MODE = b"U"
EB_BRAILLE_DISPLAY_STATIC = b"S"
EB_SYSTEM_IDENTITY = b"I"
EB_SYSTEM_DISPLAY_LENGTH = b"G"
EB_SYSTEM_TYPE = b"T"
EB_SYSTEM_PROTOCOL = b"P"
EB_SYSTEM_FRAME_LENGTH = b"M"
EB_ENCRYPTION_KEY = b"Z"
EB_MODE_DRIVER = b"P"
EB_MODE_INTERNAL = b"I"
EB_IRIS_TEST = b"T"
EB_IRIS_TEST_sub = b"L"
EB_VISU = b"V"
EB_VISU_DOT = b"D"
EB_CONNECTION_NAME = b"n"
EB_FALSE = b"0"
EB_TRUE = b"1"

KEYS_STICK = {
    0x10000: "joystick1Up", 0x20000: "joystick1Down", 0x40000: "joystick1Right", 0x80000: "joystick1Left",
    0x100000: "joystick1Center",
    0x1000000: "joystick2Up", 0x2000000: "joystick2Down", 0x4000000: "joystick2Right",
    0x8000000: "joystick2Left", 0x10000000: "joystick2Center",
}
KEYS_ESYS = {
    0x01: "switch1Right", 0x02: "switch1Left", 0x04: "switch2Right", 0x08: "switch2Left",
    0x10: "switch3Right", 0x20: "switch3Left", 0x40: "switch4Right", 0x80: "switch4Left",
    0x100: "switch5Right", 0x200: "switch5Left", 0x400: "switch6Right", 0x800: "switch6Left",
    **KEYS_STICK,
}
KEYS_IRIS = {
    0x01: "l1", 0x02: "l2", 0x04: "l3", 0x08: "l4", 0x10: "l5", 0x20: "l6", 0x40: "l7", 0x80: "l8",
    0x100: "upArrow", 0x200: "downArrow", 0x400: "rightArrow", 0x800: "leftArrow",
}
KEYS_ESITIME = {
    0x01: "l1", 0x02: "l2", 0x04: "l3", 0x08: "l4", 0x10: "l5", 0x20: "l6", 0x40: "l7", 0x80: "l8",
    **KEYS_STICK,
}
KEYS_BNOTE = KEYS_ESYS
KEYS_BBOOK = KEYS_ESITIME

DEVICE_TYPES = {
    0x01: "Iris 20", 0x02: "Iris 40", 0x03: "Iris S20", 0x04: "Iris S32", 0x05: "Iris KB20", 0x06: "IrisKB 40",
    0x07: "Esys 12", 0x08: "Esys 40", 0x09: "Esys Light 40", 0x0A: "Esys 24", 0x0B: "Esys 64", 0x0C: "Esys 80",
    0x0E: "Esytime 32", 0x0F: "Esytime 32 standard", 0x10: "Esytime evo 32", 0x11: "Esytime evo 32 standard",
    0x12: "bnote", 0x13: "bnote 2", 0x14: "bbook", 0x15: "bbook 2",
}


def tasti_del_modello(tipo: int) -> dict[int, str]:
    """I tasti di comando di un tipo di barra (il byte di EB_SYSTEM_TYPE)."""
    if 0x01 <= tipo <= 0x06:
        return KEYS_IRIS
    if 0x07 <= tipo <= 0x0D:
        return KEYS_ESYS
    if 0x0E <= tipo <= 0x11:
        return KEYS_ESITIME
    if 0x12 <= tipo <= 0x13:
        return KEYS_BNOTE
    if 0x14 <= tipo <= 0x15:
        return KEYS_BBOOK
    return {}


# --- pacchetti (niente I/O) -------------------------------------------------------------------------

def pacchetto(tipo: bytes, sotto: bytes, dati: bytes = b"", frame: int | None = None) -> bytes:
    """Un pacchetto da mandare. Con `frame` (protocollo 3.0 con ACK) il numero va prima dell'ETX; la
    lunghezza resta quella senza il frame, come fa NVDA."""
    lunghezza = len(dati) + 4
    p = bytearray(STX + lunghezza.to_bytes(2, "big") + tipo + sotto + bytes(dati) + ETX)
    if frame is not None:
        p.insert(-1, frame)
    return bytes(p)


def frame_dopo(frame: int) -> int:
    """I frame vanno da 0x20 a 0x7F e poi ricominciano."""
    return frame + 1 if frame < 0x7F else 0x20


def blocchi_hid(p: bytes, dim_scrittura: int) -> list[bytes]:
    """Il pacchetto in rapporti HID: 0x00, poi dim_scrittura - 1 byte del pacchetto riempiti di 0x55."""
    blocco = dim_scrittura - 1
    if blocco <= 0:
        raise ValueError(f"rapporto d'uscita troppo corto ({dim_scrittura} byte)")
    out = []
    for i in range(0, len(p), blocco):
        pezzo = p[i:i + blocco]
        out.append(b"\x00" + pezzo + b"\x55" * (blocco - len(pezzo)))
    return out


def celle_pacchetto(celle: list[int], frame: int | None = None) -> bytes:
    """Il pacchetto che scrive le celle sulla barra."""
    return pacchetto(EB_BRAILLE_DISPLAY, EB_BRAILLE_DISPLAY_STATIC, bytes(c & 0xFF for c in celle), frame)


def rapporto_hid(rapporto: bytes, resto: bytes = b"") -> tuple[tuple | None, bytes]:
    """Un rapporto d'ingresso HID (con lo 0 del numero di rapporto davanti). Dà (cosa, resto):
    cosa è ("ack", frame), ("pacchetto", tipo, sotto, dati) o None; resto è un pacchetto a metà che
    continua nel rapporto dopo (NVDA lo voleva fare, ma un errore di battitura glielo impediva)."""
    if not rapporto or rapporto[0] != 0:
        return None, b""
    dati = (resto + rapporto[1:]) if resto else rapporto[1:]
    if dati[:1] == ACK:
        return (("ack", dati[1]) if len(dati) > 1 else None), b""
    if dati[:1] != STX or len(dati) < 3:
        return None, b""
    lunghezza = int.from_bytes(dati[1:3], "big") - 2
    corpo = dati[3:3 + lunghezza]
    if len(corpo) < lunghezza or dati[3 + lunghezza:4 + lunghezza] != ETX:
        if len(corpo) < lunghezza and len(dati) < 1024:
            return None, dati   # continua nel prossimo rapporto
        return None, b""
    return ("pacchetto", corpo[:1], corpo[1:2], corpo[2:]), b""


def corpo_seriale(primo: bytes, leggi) -> tuple | None:
    """Un pacchetto dalla seriale: `primo` è il byte arrivato, `leggi(n)` dà i seguenti. Come in NVDA,
    l'ETX non si legge qui: arriva dopo come byte a sé e si ignora."""
    if primo == ACK:
        f = leggi(1)
        return ("ack", f[0]) if f else None
    if primo != STX:
        return None
    n = leggi(2)
    if len(n) < 2:
        return None
    lunghezza = int.from_bytes(n, "big") - 2
    corpo = leggi(lunghezza) if lunghezza > 0 else b""
    if len(corpo) < lunghezza:
        log.debug("Eurobraille: pacchetto incompleto %s", (primo + n + corpo).hex())
        return None
    return ("pacchetto", corpo[:1], corpo[1:2], corpo[2:])


# --- tasti (niente I/O) -----------------------------------------------------------------------------

class StatoTasti:
    """I tasti premuti, per gruppo, e quando diventano un gesto: la logica di _handleKeyPacket di NVDA.
    `pacchetto(gruppo, dati)` dà la fotografia dei tasti del gesto (gruppo -> bit) o None."""

    def __init__(self, iris: bool = False):
        self.iris = iris
        self.giu: dict[bytes, int] = {}
        self._ignora_rilasci = False

    def pacchetto(self, gruppo: bytes, dati: bytes) -> dict[bytes, int] | None:
        if gruppo in (EB_KEY_USB_HID_MODE, EB_KEY_QWERTY):
            return None
        if gruppo == EB_KEY_INTERACTIVE and dati[:1] == EB_KEY_INTERACTIVE_REPETITION:
            return None
        arg = int.from_bytes(dati, "big")
        if arg == self.giu.get(gruppo, 0):
            return None   # ripetizione
        self.giu[gruppo] = self.giu.get(gruppo, 0) | arg
        comando = not self.iris and gruppo == EB_KEY_COMMAND
        gesto = None
        if comando and arg >= self.giu[gruppo]:
            self._ignora_rilasci = False   # comincia un gesto con i tasti di comando
            return None
        if not comando or not self._ignora_rilasci:
            gesto = {g: v for g, v in self.giu.items() if v}
            self._ignora_rilasci = not self.iris and (
                gruppo == EB_KEY_COMMAND or self.giu.get(EB_KEY_COMMAND, 0) > 0)
        if comando:
            self.giu[gruppo] = arg
        else:
            del self.giu[gruppo]
        return gesto


def nomi_nvda(giu: dict[bytes, int], tasti: dict[int, str]) -> tuple[list[str], list[int]]:
    """I nomi di NVDA (gestures.InputGesture) e le celle di instradamento di una fotografia dei tasti."""
    nomi, celle = [], []
    for gruppo, v in giu.items():
        if gruppo == EB_KEY_BRAILLE:
            nomi.extend(f"dot{i + 1}" for i in range(8) if v & (1 << i))
            if v & 0x200:
                nomi.append("space")
            if v & 0x100:
                nomi.append("backSpace")
        elif gruppo == EB_KEY_INTERACTIVE:
            celle.append((v & 0xFF) - 1)
            nomi.append("doubleRouting" if v >> 8 == EB_KEY_INTERACTIVE_DOUBLE_CLICK[0] else "routing")
        elif gruppo == EB_KEY_COMMAND:
            nomi.extend(n for bit, n in tasti.items() if v & bit)
    return nomi, celle


# Dove la mappa dei gesti di NVDA dà a un tasto lo scorrimento, la riga o una freccia/Invio, il nome comune.
_COMUNI = {
    "switch1Left": "indietro", "l1": "indietro", "switch1Right": "avanti", "l8": "avanti",
    "joystick1Up": "bilanciere_su", "joystick1Down": "bilanciere_giu",
    "joystick2Up": "joystick_su", "joystick2Down": "joystick_giu", "joystick2Left": "joystick_sinistra",
    "joystick2Right": "joystick_destra", "joystick2Center": "joystick_centro",
    "upArrow": "joystick_su", "downArrow": "joystick_giu", "leftArrow": "joystick_sinistra",
    "rightArrow": "joystick_destra",
    "space": "spazio", **{f"dot{i}": f"punto{i}" for i in range(1, 9)},
}
_COMUNI_BNOTE = {"joystick1Left": "indietro", "joystick1Right": "avanti"}


def nomi_comuni(nomi: list[str], modello: str = "") -> set[str]:
    """Dai nomi di NVDA a quelli del gesto di Grillo. «routing» non ha nome: è la cella."""
    speciali = _COMUNI_BNOTE if modello.lower().startswith("bnote") else {}
    out = set()
    for n in nomi:
        if n == "routing":
            continue
        out.add(speciali.get(n) or _COMUNI.get(n) or n.lower())
    return out


# --- il driver ----------------------------------------------------------------------------------------

class Driver(io.DriverBarra):
    def __init__(self, trovato, su_gesto, su_persa, lampeggia: bool = True):
        super().__init__(su_gesto, su_persa, lampeggia)
        self._hid = trovato.tipo == "hid"
        self._porta = None
        self._resto = b""
        self._tipo: str | None = None
        self._tasti: dict[int, str] = {}
        self._stato = StatoTasti()
        self._dati_sistema: dict[bytes, bytes] = {}
        self._con_ack = False
        self._frame = 0x20
        self._in_attesa: dict[int, bytes] = {}
        self._ack = threading.Event()
        self._blocco_scrivi = threading.Lock()
        if self._hid:
            porta = io.PortaHid(trovato.dove, self._ricevi, self._persa)
        else:
            porta = io.PortaSeriale(trovato.dove, self._ricevi, self._persa, velocita=BAUD_RATE, parita="E",
                                    attesa=TIMEOUT, attesa_scrittura=TIMEOUT)
        self._porta = porta
        try:
            for _ in range(3):
                self._manda_pacchetto(EB_SYSTEM, EB_SYSTEM_IDENTITY)
                self._manda_pacchetto(EB_VISU, EB_VISU_DOT, EB_FALSE)
                # L'identificazione arriva in più pacchetti: si aspetta che smettano.
                while porta.aspetta(2 * TIMEOUT):
                    continue
                if self.celle and self._tipo:
                    break
        except Exception:
            porta.chiudi()
            raise
        if not (self.celle and self._tipo):
            porta.chiudi()
            raise OSError("nessuna risposta")
        self.nome = f"Eurobraille {self._tipo}"
        self._stato = StatoTasti(iris=self._tipo.startswith("Iris"))
        log.info("Eurobraille: trovata %s (%s, %s), %d celle, protocollo %s, ACK %s", self._tipo,
                 trovato.tipo, trovato.dove, self.celle,
                 self._dati_sistema.get(EB_SYSTEM_PROTOCOL, b"?").decode("latin-1"), self._con_ack)
        if self._bnote_bbook():
            self._manda_pacchetto(EB_SYSTEM, EB_CONNECTION_NAME, nome_connessione(trovato.dove))
        self._parti()

    def _bnote_bbook(self) -> bool:
        return bool(self._tipo) and self._tipo.startswith(("bnote", "bbook"))

    # scrittura

    def _manda_pacchetto(self, tipo: bytes, sotto: bytes, dati: bytes = b"") -> int | None:
        with self._blocco_scrivi:
            frame = None
            if self._con_ack:
                frame = self._frame
                self._frame = frame_dopo(frame)
            p = pacchetto(tipo, sotto, dati, frame)
            if frame is not None:
                self._in_attesa[frame] = p
                self._ack.clear()
            if self._hid:
                for b in blocchi_hid(p, self._porta.dim_scrittura):
                    self._porta.scrivi(b)
            else:
                self._porta.scrivi(p)
            return frame

    def _manda(self, celle: list[int]) -> None:
        frame = self._manda_pacchetto(EB_BRAILLE_DISPLAY, EB_BRAILLE_DISPLAY_STATIC, bytes(celle[:self.celle]))
        if frame is not None and not self._ack.wait(TIMEOUT):
            # Come il timeout dell'ACK in NVDA: si va avanti lo stesso.
            log.debug("Eurobraille: nessun ACK per il frame %#x", frame)
            self._in_attesa.pop(frame, None)

    def _spegni(self) -> None:
        try:
            if self._bnote_bbook():
                self._manda_pacchetto(EB_SYSTEM, EB_CONNECTION_NAME, b"")
        except Exception:
            log.debug("Eurobraille: nome della connessione non tolto", exc_info=True)
        finally:
            # Come NVDA: chiudere subito può lasciare la barra in uno stato da cui non si ricollega.
            time.sleep(TIMEOUT)
            self._porta.chiudi()

    # lettura

    def _ricevi(self, dati: bytes) -> None:
        if self._hid:
            cosa, self._resto = rapporto_hid(dati, self._resto)
        else:
            porta = self._porta
            if porta is None:
                return
            cosa = corpo_seriale(dati[:1], porta.leggi)
        if cosa is None:
            if self._hid and not self._resto and dati[1:2] not in (b"", b"\x00", b"\x55"):
                log.debug("Eurobraille: rapporto ignorato %s", dati.hex())
            return
        if cosa[0] == "ack":
            self._su_ack(cosa[1])
        else:
            self._pacchetto(*cosa[1:])

    def _su_ack(self, frame: int) -> None:
        if not self._con_ack:
            log.debug("Eurobraille: ACK per il frame %#x senza ACK attivi", frame)
            return
        if self._in_attesa.pop(frame, None) is None:
            log.debug("Eurobraille: ACK per il frame %#x non atteso", frame)
        self._ack.set()

    def _pacchetto(self, tipo: bytes, sotto: bytes, dati: bytes) -> None:
        if tipo == EB_SYSTEM:
            self._sistema(sotto, dati)
        elif tipo == EB_MODE:
            if sotto == EB_MODE_DRIVER:
                log.debug("Eurobraille: la barra è tornata al driver")
                self.ridisegna()   # la barra ha perso la riga mentre era nel suo modo interno
            elif sotto == EB_MODE_INTERNAL:
                log.debug("Eurobraille: la barra è passata al modo interno")
        elif tipo == EB_KEY:
            self._tasto(sotto, dati)
        elif tipo == EB_IRIS_TEST and sotto == EB_IRIS_TEST_sub:
            # La Iris manda un ping ogni due secondi: si rimanda indietro.
            self._manda_pacchetto(tipo, sotto, dati)
        elif tipo in (EB_VISU, EB_ENCRYPTION_KEY):
            pass
        else:
            log.debug("Eurobraille: pacchetto ignorato %s", (tipo + sotto + dati).hex())

    def _sistema(self, sotto: bytes, dati: bytes) -> None:
        if sotto == EB_SYSTEM_TYPE and dati:
            self._tipo = DEVICE_TYPES.get(dati[0], f"tipo {dati[0]:#04x}")
            self._tasti = tasti_del_modello(dati[0])
            if not self._tasti:
                log.debug("Eurobraille: tipo di barra sconosciuto %s", dati.hex())
        elif sotto == EB_SYSTEM_DISPLAY_LENGTH and dati:
            self.celle = dati[0]
        elif sotto == EB_SYSTEM_PROTOCOL and self._hid:
            try:
                self._con_ack = float(dati.rstrip(b"\x00 ")[:4]) >= 3.0
            except ValueError:
                pass
        elif sotto == EB_SYSTEM_IDENTITY:
            return   # fine delle informazioni di sistema
        self._dati_sistema[sotto] = dati.rstrip(b"\x00 ")

    def _tasto(self, gruppo: bytes, dati: bytes) -> None:
        if not self._tipo:
            return
        if gruppo == EB_KEY_USB_HID_MODE:
            log.debug("Eurobraille: simulazione della tastiera HID %s", dati == EB_TRUE)
            return
        foto = self._stato.pacchetto(gruppo, dati)
        if foto is None:
            return
        nomi, celle = nomi_nvda(foto, self._tasti)
        self._gesto(nomi_comuni(nomi, self._tipo), [c for c in celle if c >= 0])


def nome_connessione(porta: str) -> bytes:
    """Il nome che b.note e b.book mostrano per la connessione: come NVDA («NVDA/05» per COM5), con Grillo."""
    m = re.match(r".*?([0-9]+)$", porta or "")
    return f"Grillo/{int(m.group(1)):02d}".encode() if m else b"Grillo"
