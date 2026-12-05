# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
# Portato da brailleDisplayDrivers/baum.py di NVDA (GPL-2.0-or-later, qui sotto GPL-3.0-or-later):
# Copyright (C) 2010-2026 NV Access Limited, Babbage B.V., Leonard de Ruijter
"""Le barre Baum, HumanWare (Brailliant prima serie, Pronto!, VarioUltra), APH (Refreshabraille) e Orbit
Reader con il protocollo Baum. SPERIMENTALE: portato da NVDA senza una barra vera per provarlo.

Il protocollo:
- seriale (USB-seriale FTDI e simili, 19200 baud, 8N1): ogni pacchetto comincia con ESC (0x1B), poi il
  comando e gli argomenti; un ESC dentro gli argomenti si raddoppia;
- HID: un rapporto per pacchetto, il cui numero è il comando, senza ESC.

Al collegamento si chiede l'identità: in seriale si spegne e si riaccende il protocollo (la barra risponde
con nome, numero di serie e celle), in HID si accende il protocollo (serve all'Orbit Reader 20; Pronto! e
VarioUltra non lo conoscono) e si chiedono le informazioni.

I tasti arrivano come mappe di bit per gruppo (tasti del display, instradamento, tastiera braille,
joystick): una combinazione diventa un gesto quando si lascia il primo tasto, come in NVDA.

Non c'è: Bluetooth (in NVDA si riconosce dal nome del dispositivo; qui servirebbe un'altra ricerca), la
configurazione e le mappe dei gesti di inputCore (i nomi dei tasti sono tradotti qui sotto in quelli comuni
di braille_hid.NOMI dove NVDA dà loro lo stesso comando).
"""

import io
import logging

from .. import braille_io

log = logging.getLogger("grillo.barra")

NOME = "Baum"

TIMEOUT = 0.2
BAUD_RATE = 19200

ESCAPE = 0x1B

BAUM_DISPLAY_DATA = 0x01
BAUM_CELL_COUNT = 0x01
BAUM_REQUEST_INFO = 0x02
BAUM_PROTOCOL_ONOFF = 0x15
BAUM_COMMUNICATION_CHANNEL = 0x16
BAUM_POWERDOWN = 0x17
BAUM_ROUTING_KEYS = 0x22
BAUM_DISPLAY_KEYS = 0x24
BAUM_ROUTING_KEY = 0x27
BAUM_BRAILLE_KEYS = 0x33
BAUM_JOYSTICK_KEYS = 0x34
BAUM_DEVICE_ID = 0x84
BAUM_SERIAL_NUMBER = 0x8A

BAUM_RSP_LENGTHS = {
    BAUM_CELL_COUNT: 1,
    BAUM_POWERDOWN: 1,
    BAUM_COMMUNICATION_CHANNEL: 1,
    BAUM_DISPLAY_KEYS: 1,
    BAUM_ROUTING_KEY: 1,
    BAUM_BRAILLE_KEYS: 2,
    BAUM_JOYSTICK_KEYS: 1,
    BAUM_DEVICE_ID: 16,
    BAUM_SERIAL_NUMBER: 8,
}

# I nomi dei tasti per bit, come in NVDA ma con i nomi comuni di Grillo dove la mappa dei gesti di NVDA dà
# lo stesso comando: d2/d5 scorrono indietro/avanti, d1/d3 riga prima/dopo, il joystick fa frecce e Invio.
# Sulla tastiera braille b1-b8 sono i punti e b9/b10 le due barre spaziatrici (NVDA: «space = keys & 0x3»).
KEY_NAMES = {
    BAUM_ROUTING_KEYS: None,
    BAUM_ROUTING_KEY: None,
    BAUM_DISPLAY_KEYS: ("bilanciere_su", "indietro", "bilanciere_giu", "d4", "avanti", "d6"),
    BAUM_BRAILLE_KEYS: (
        "spazio", "spazio", "b11", None, "c1", "c2", "c3", "c4",                     # primo byte
        "punto1", "punto2", "punto3", "punto4", "punto5", "punto6", "punto7", "punto8",  # secondo byte
    ),
    BAUM_JOYSTICK_KEYS: ("joystick_su", "joystick_sinistra", "joystick_giu", "joystick_destra",
                         "joystick_centro"),
}

# (tipo, vid, pid) come registerAutomaticDetection di NVDA. Alcune (Orbit Reader, Refreshabraille,
# VarioUltra) sanno anche fare l'HID braille standard, che Grillo gestisce già: come NVDA si prova prima
# il driver del produttore.
_HID = (
    (0x0904, 0x3001),  # RefreshaBraille 18
    (0x0904, 0x6101),  # VarioUltra 20
    (0x0904, 0x6103),  # VarioUltra 32
    (0x0904, 0x6102),  # VarioUltra 40
    (0x0904, 0x4004),  # Pronto! 18 V3
    (0x0904, 0x4005),  # Pronto! 40 V3
    (0x0904, 0x4007),  # Pronto! 18 V4
    (0x0904, 0x4008),  # Pronto! 40 V4
    (0x0904, 0x6001),  # SuperVario2 40
    (0x0904, 0x6002),  # SuperVario2 24
    (0x0904, 0x6003),  # SuperVario2 32
    (0x0904, 0x6004),  # SuperVario2 64
    (0x0904, 0x6005),  # SuperVario2 80
    (0x0904, 0x6006),  # Brailliant2 40
    (0x0904, 0x6007),  # Brailliant2 24
    (0x0904, 0x6008),  # Brailliant2 32
    (0x0904, 0x6009),  # Brailliant2 64
    (0x0904, 0x600A),  # Brailliant2 80
    (0x0904, 0x6201),  # Vario 340
    (0x0483, 0xA1D3),  # Orbit Reader 20
    (0x0483, 0xA366),  # Orbit Reader 40
    (0x0904, 0x6301),  # Vario 4
)
_SERIALE = (
    (0x0403, 0xFE70),  # Vario 40
    (0x0403, 0xFE71),  # PocketVario
    (0x0403, 0xFE72),  # SuperVario/Brailliant 40
    (0x0403, 0xFE73),  # SuperVario/Brailliant 32
    (0x0403, 0xFE74),  # SuperVario/Brailliant 64
    (0x0403, 0xFE75),  # SuperVario/Brailliant 80
    (0x0904, 0x2001),  # EcoVario 24
    (0x0904, 0x2002),  # EcoVario 40
    (0x0904, 0x2007),  # VarioConnect/BrailleConnect 40
    (0x0904, 0x2008),  # VarioConnect/BrailleConnect 32
    (0x0904, 0x2009),  # VarioConnect/BrailleConnect 24
    (0x0904, 0x2010),  # VarioConnect/BrailleConnect 64
    (0x0904, 0x2011),  # VarioConnect/BrailleConnect 80
    (0x0904, 0x2014),  # EcoVario 32
    (0x0904, 0x2015),  # EcoVario 64
    (0x0904, 0x2016),  # EcoVario 80
    (0x0904, 0x3000),  # RefreshaBraille 18
)
# I nomi Bluetooth che riconosce NVDA (registerAutomaticDetection): la porta seriale Bluetooth si sceglie da qui.
NOMI_BLUETOOTH = ("Baum SuperVario", "Baum PocketVario", "Baum SVario", "HWG Brailliant", "Refreshabraille",
                  "VarioConnect", "BrailleConnect", "Pronto!", "VarioUltra", "Orbit Reader 20", "Orbit Reader 40",
                  "Vario 4")
DISPOSITIVI = [("hid", v, p) for v, p in _HID] + [("seriale", v, p) for v, p in _SERIALE]

# Le porte: nomi del modulo, così le prove le possono sostituire.
PortaHid = braille_io.PortaHid
PortaSeriale = braille_io.PortaSeriale


# --- pezzi puri del protocollo ------------------------------------------------------------------

def raddoppia_esc(dati: bytes) -> bytes:
    """In seriale un ESC negli argomenti si manda due volte."""
    return bytes(dati).replace(bytes([ESCAPE]), bytes([ESCAPE, ESCAPE]))


def pacchetto(comando: int, arg: bytes = b"", hid: bool = False) -> bytes:
    """Un comando per la barra: in HID il rapporto (numero = comando), in seriale ESC, comando, argomenti."""
    arg = bytes(arg)
    if hid:
        return bytes([comando]) + arg
    return bytes([ESCAPE, comando]) + raddoppia_esc(arg)


def lunghezza(comando: int, celle: int) -> int:
    """Quanti byte di argomento seguono il comando (come _onReceive di NVDA)."""
    if comando == BAUM_ROUTING_KEYS:
        return 10 if celle > 40 else 5
    return BAUM_RSP_LENGTHS.get(comando, 0)


def leggi_arg(leggi, n: int) -> bytes:
    """Da una porta seriale, n byte di argomento togliendo il raddoppio degli ESC (BRLTTY fa lo stesso;
    NVDA non lo fa, ma una mappa di bit con 0x1B lo sfaserebbe)."""
    out = bytearray()
    while len(out) < n:
        b = leggi(1)
        if not b:
            break
        if b[0] == ESCAPE:
            dopo = leggi(1)
            if dopo and dopo[0] != ESCAPE:
                log.debug("Baum: ESC non raddoppiato negli argomenti (%s)", dopo.hex())
        out += b
    return bytes(out)


def identita(arg: bytes) -> str:
    """Il nome che la barra dà di sé: i nomi corti finiscono con zeri o spazi."""
    return bytes(arg).rstrip(b"\0 ").decode("latin-1")


def nomi_tasti(comando: int, valore: int, celle: int = 0) -> tuple[list[str], list[int]]:
    """Da un gruppo di tasti premuti (mappa di bit) ai nomi e alle celle di instradamento (da 0)."""
    if comando in (BAUM_ROUTING_KEYS, BAUM_ROUTING_KEY):
        limite = celle if celle > 0 else valore.bit_length()
        return [], [i for i in range(limite) if valore & (1 << i)]
    nomi = []
    for i, nome in enumerate(KEY_NAMES.get(comando) or ()):
        if nome and valore & (1 << i) and nome not in nomi:
            nomi.append(nome)
    return nomi, []


class Tasti:
    """Lo stato dei tasti giù per gruppo, come _handleResponse di NVDA: il primo rilascio manda tutta la
    combinazione, gli altri rilasci della stessa combinazione si ignorano."""

    def __init__(self):
        self.giu: dict[int, int] = {}
        self._ignora = False

    def pacchetto(self, comando: int, arg: bytes, celle: int = 0) -> tuple[list[str], list[int]] | None:
        """Un pacchetto di tasti; restituisce (nomi, celle) se parte un gesto."""
        valore = sum(b << (i * 8) for i, b in enumerate(arg))
        prima = self.giu.get(comando, 0)
        if comando == BAUM_ROUTING_KEY and valore > 0:
            # BAUM_ROUTING_KEY dà il numero del tasto (da 1), non una mappa: si accumula.
            valore = prima | (1 << (valore - 1))
        gesto = None
        if valore < prima:
            if not self._ignora:
                nomi, instrada = [], []
                for gruppo, v in self.giu.items():
                    n, c = nomi_tasti(gruppo, v, celle)
                    nomi += n
                    instrada += c
                gesto = (nomi, instrada)
                self._ignora = True
        else:
            self._ignora = False
        if valore > 0:
            self.giu[comando] = valore
        elif prima:
            del self.giu[comando]  # NVDA #3541: un gruppo senza tasti giù non conta più
        return gesto


# --- il driver ----------------------------------------------------------------------------------

class Driver(braille_io.DriverBarra):
    def __init__(self, trovato, su_gesto, su_persa, lampeggia: bool = True):
        super().__init__(su_gesto, su_persa, lampeggia)
        self._hid = trovato.tipo == "hid"
        self._celle = 0
        self._id: str | None = None
        self._tasti = Tasti()
        self._porta = None
        if self._hid:
            porta = PortaHid(trovato.dove, self._ricevi, self._persa)
        else:
            porta = PortaSeriale(trovato.dove, self._ricevi, self._persa, velocita=BAUD_RATE, parita="N",
                                 attesa=TIMEOUT, attesa_scrittura=TIMEOUT)
        self._porta = porta
        try:
            if self._hid:
                try:
                    self._richiesta(BAUM_PROTOCOL_ONOFF, b"\x01")  # essenziale per l'Orbit Reader 20
                except OSError:
                    pass  # Pronto! e VarioUltra non conoscono BAUM_PROTOCOL_ONOFF
                # Anche dove c'è, accendere il protocollo non sempre dà le informazioni: si chiedono.
                self._richiesta(BAUM_REQUEST_INFO, b"\x00")
            else:
                # Se il protocollo è già acceso, riaccenderlo non dà niente: prima si spegne.
                self._richiesta(BAUM_PROTOCOL_ONOFF, b"\x00")
                # Questo fa arrivare identità, numero di serie e celle; due volte se la prima si perde.
                self._richiesta(BAUM_PROTOCOL_ONOFF, b"\x01")
                self._richiesta(BAUM_PROTOCOL_ONOFF, b"\x01")
            for _ in range(3):
                porta.aspetta(TIMEOUT)
                if self._celle and self._id:
                    break
        except Exception:
            porta.chiudi()
            raise
        if not self._celle:
            porta.chiudi()
            raise OSError("nessuna risposta")
        self.celle = self._celle
        self.nome = self._id or f"Baum {trovato.nome}".strip()
        log.info("Baum: trovata %s con %d celle (%s %s)", self.nome, self.celle, trovato.tipo, trovato.dove)
        self._parti()

    def _richiesta(self, comando: int, arg: bytes = b"") -> None:
        self._porta.scrivi(pacchetto(comando, arg, self._hid))

    def _manda(self, celle: list[int]) -> None:
        self._richiesta(BAUM_DISPLAY_DATA, bytes(c & 0xFF for c in celle))

    def _spegni(self) -> None:
        try:
            self._richiesta(BAUM_PROTOCOL_ONOFF, b"\x00")
        except OSError:
            pass  # alcune barre non conoscono BAUM_PROTOCOL_ONOFF
        finally:
            self._porta.chiudi()

    def _ricevi(self, dati: bytes) -> None:
        porta = self._porta
        if self._hid:
            flusso = io.BytesIO(dati)  # il rapporto intero: il primo byte è il comando
            leggi = flusso.read
        else:
            if dati != bytes([ESCAPE]):
                log.debug("Baum: byte prima di ESC ignorato: %s", bytes(dati).hex())
                return
            if porta is None:
                return

            def leggi(n, _p=porta):
                return leggi_arg(_p.leggi, n)
        c = leggi(1)
        if not c:
            return
        comando = c[0]
        arg = leggi(lunghezza(comando, self._celle))
        if self._hid and comando == BAUM_DEVICE_ID and arg == b"Refreshabraille ":
            # La Refreshabraille ha 18 byte di identità invece di 16. (In NVDA il confronto è con una
            # stringa e non riesce mai; in HID il resto è nello stesso rapporto, quindi qui si prende.)
            arg += leggi(2)
        self._risposta(comando, arg)

    def _risposta(self, comando: int, arg: bytes) -> None:
        if comando == BAUM_CELL_COUNT:
            if arg:
                self._celle = arg[0]
                if self.celle and arg[0] != self.celle:
                    log.info("Baum: la barra dice %d celle (erano %d)", arg[0], self.celle)
        elif comando == BAUM_DEVICE_ID:
            self._id = identita(arg)
            log.info("Baum: identità «%s»", self._id)
        elif comando in KEY_NAMES:
            gesto = self._tasti.pacchetto(comando, arg, self._celle)
            if gesto is not None:
                self._gesto(*gesto)
        elif comando == BAUM_POWERDOWN:
            log.debug("Baum: spegnimento")
        elif comando in (BAUM_COMMUNICATION_CHANNEL, BAUM_SERIAL_NUMBER):
            pass
        else:
            log.debug("Baum: pacchetto sconosciuto %02x %s", comando, arg.hex())
