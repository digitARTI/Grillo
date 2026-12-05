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

NOME = "HumanWare Brailliant"

VID = 0x1C71

# Gli apparecchi che hanno anche l'HID standard: di questi si prende solo la collezione HumanWare.
HID_PAGINA_HUMANWARE = {
    0xC111: "APH Mantis Q40",
    0xC101: "APH Chameleon 20",
    0xC131: "Brailliant BI 40X",
    0xC141: "Brailliant BI 20X",
}
# Gli altri HID (NVDA li prende senza guardare la pagina).
HID_ALTRI = {
    0xC121: "HumanWare BrailleOne 20",
    0xCE01: "NLS eReader 20",
    0xC006: "Brailliant BI 32/40/80",
    0xC022: "Brailliant BI 14",
    0xC00A: "BrailleNote Touch",
    0xC00E: "BrailleNote Touch v2",
}
SERIALI = {
    0xC005: "Brailliant BI 32/40/80",
    0xC021: "Brailliant BI 14",
}
MODELLI = {**HID_PAGINA_HUMANWARE, **HID_ALTRI}

# I nomi Bluetooth delle porte seriali che riconosce NVDA («Brailliant 80» è un nome intero, non un prefisso,
# ma nessun altro nome comincia così). Le Brailliant via Bluetooth HID passano dall'elenco HID.
NOMI_BLUETOOTH = ("Brailliant B", "Brailliant 80", "BrailleNote Touch")
DISPOSITIVI = ([("hid", VID, pid) for pid in HID_PAGINA_HUMANWARE]
               + [("hid", VID, pid) for pid in HID_ALTRI]
               + [("seriale", VID, pid) for pid in SERIALI])

# Tempi e parametri della seriale (come in NVDA).
TIMEOUT = 0.2
BAUD_RATE = 115200
PARITA = "E"
ATTESA_DOPO_APERTURA = 1.0    # la Brailliant può non rispondere se le si parla subito dopo l'apertura
TENTATIVI = 3
ATTESA_TRA_TENTATIVI = 0.2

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
PAGINA_STANDARD = 0x41        # l'HID braille standard: lo usa braille_hid
CAPS_CELLE = 24               # il byte della feature HR_CAPS con il numero di celle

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
_COMUNI = {
    "left": "indietro", "right": "avanti", "up": "bilanciere_su", "down": "bilanciere_giu",
    # Sulle BI 32/40/80 i tasti di comando fanno lo stesso (come nella mappa di NVDA).
    "c2": "indietro", "c5": "avanti", "c1": "bilanciere_su", "c3": "bilanciere_giu",
    "stickUp": "joystick_su", "stickDown": "joystick_giu", "stickLeft": "joystick_sinistra",
    "stickRight": "joystick_destra", "stickAction": "joystick_centro",
}


def nome_tasto(codice: int) -> str | None:
    """Il nome Grillo di un tasto che non è di instradamento; None se il codice non si conosce."""
    if DOT1_KEY <= codice <= DOT8_KEY:
        return f"punto{codice - DOT1_KEY + 1}"
    if codice == SPACE_KEY:
        return "spazio"
    nvda = KEY_NAMES.get(codice)
    if nvda is None:
        return None
    return _COMUNI.get(nvda, nvda.lower())


def decodifica(codici) -> tuple[frozenset[str], tuple[int, ...]]:
    """Dai codici dei tasti di una combinazione ai nomi e alle celle (da 0) dei tasti di instradamento."""
    nomi, celle = set(), []
    for k in codici:
        if k >= FIRST_ROUTING_KEY:
            celle.append(k - FIRST_ROUTING_KEY)
            continue
        n = nome_tasto(k)
        if n is None:
            log.debug("Brailliant: tasto sconosciuto %d", k)
        else:
            nomi.add(n)
    return frozenset(nomi), tuple(sorted(celle))


def tasti_hid(rapporto: bytes) -> frozenset[int]:
    """I tasti giù in un rapporto HR_KEYS: i codici dopo il numero del rapporto, fino al primo zero."""
    return frozenset(rapporto[1:].split(b"\x00", 1)[0])


def pacchetto(tipo: bytes, dati: bytes = b"") -> bytes:
    """Un pacchetto seriale: ESC, tipo, lunghezza, dati."""
    dati = bytes(dati)
    if len(dati) > 255:
        raise ValueError("pacchetto troppo lungo")
    return HEADER + bytes(tipo) + bytes([len(dati)]) + dati


def pacchetto_celle(celle: list[int]) -> bytes:
    return pacchetto(MSG_DISPLAY, bytes(c & 0xFF for c in celle))


def rapporto_celle(celle: list[int], n: int) -> bytes:
    """Il rapporto d'uscita HID con le celle: id, modulo 1, posizione 0, lunghezza, celle."""
    return HR_BRAILLE + b"\x01\x00" + bytes([n & 0xFF]) + bytes(c & 0xFF for c in celle)


def celle_da_caps(caps: bytes, dim_scrittura: int) -> int:
    """Le celle di una barra HID: quelle della feature HR_CAPS, o se lì non ci sono la lunghezza del
    rapporto d'uscita meno 4 (id, modulo, posizione, lunghezza)."""
    if len(caps) > CAPS_CELLE and caps[CAPS_CELLE] > 0:
        return caps[CAPS_CELLE]
    log.debug("Brailliant: HR_CAPS senza numero di celle, uso la lunghezza del rapporto d'uscita")
    return max(0, (dim_scrittura or 0) - 4)


def celle_da_init(dati: bytes) -> int | None:
    """Le celle dalla risposta seriale MSG_INIT_RESP; None se la barra non permette di comunicare."""
    if len(dati) < 3:
        return None
    if dati[0] != 0:
        log.debug("Brailliant: la barra dice che la comunicazione non è permessa")
        return None
    return dati[2]


def hid_accettato(trovato) -> bool:
    """Come i filtri di NVDA: per gli apparecchi che hanno anche l'HID standard solo la collezione con la
    pagina HumanWare; per gli altri qualunque collezione, tranne quella braille standard."""
    if trovato.pid in HID_PAGINA_HUMANWARE:
        return trovato.pagina == HID_USAGE_PAGE
    # Né la braille standard né tastiera (0x01) o tasti multimediali (0x0C): quelle collezioni Windows non le
    # lascia aprire, e sembrerebbe una barra «usata da un altro programma».
    return trovato.pagina not in (PAGINA_STANDARD, 0x01, 0x0C)


class Combinazioni:
    """I tasti giù e quando mandare il gesto: al primo rilascio di una combinazione, poi si ignorano gli
    altri rilasci finché non si preme di nuovo (come _handleKeyRelease di NVDA)."""

    def __init__(self):
        self.giu: frozenset[int] = frozenset()
        self._ignora = False

    def _rilascio(self) -> frozenset[int] | None:
        if self._ignora or not self.giu:
            return None
        self._ignora = True
        return self.giu

    def rapporto(self, giu: frozenset[int]) -> frozenset[int] | None:
        """HID: lo stato intero dei tasti. Restituisce la combinazione finita, se c'è."""
        out = None
        if len(giu) > len(self.giu):
            self._ignora = False
        elif len(giu) < len(self.giu):
            out = self._rilascio()
        self.giu = frozenset(giu)
        return out

    def premuto(self, k: int) -> None:
        self.giu = self.giu | {k}
        self._ignora = False

    def lasciato(self, k: int) -> frozenset[int] | None:
        out = self._rilascio()
        self.giu = self.giu - {k}
        return out


class Driver(braille_io.DriverBarra):
    def __init__(self, trovato, su_gesto, su_persa, lampeggia: bool = True):
        super().__init__(su_gesto, su_persa, lampeggia)
        self._hid = trovato.tipo == "hid"
        self._tasti = Combinazioni()
        self._celle_init = 0
        self._porta = None   # il thread di lettura può partire prima che l'apertura torni
        if self._hid and not hid_accettato(trovato):
            raise OSError(f"collezione HID con pagina {trovato.pagina:#x}: non è quella HumanWare")
        if self._hid:
            self._porta = braille_io.PortaHid(trovato.dove, self._ricevi_hid, self._persa)
        else:
            self._porta = braille_io.PortaSeriale(trovato.dove, self._ricevi_seriale, self._persa,
                                                  velocita=BAUD_RATE, parita=PARITA, attesa=TIMEOUT,
                                                  attesa_scrittura=TIMEOUT)
        celle = 0
        try:
            time.sleep(ATTESA_DOPO_APERTURA)
            for tentativo in range(TENTATIVI):
                if tentativo:
                    time.sleep(ATTESA_TRA_TENTATIVI)
                celle = self._prova()
                if celle:
                    break
        except Exception:
            self._porta.chiudi()
            raise
        if not celle:
            self._porta.chiudi()
            raise OSError("nessuna risposta")
        self.celle = celle
        self.nome = MODELLI.get(trovato.pid) or SERIALI.get(trovato.pid) or trovato.nome or NOME
        log.info("Brailliant: %s, %d celle (%s su %s)", self.nome, celle, trovato.tipo, trovato.dove)
        self._parti()

    def _prova(self) -> int:
        if self._hid:
            try:
                caps = self._porta.leggi_feature(HR_CAPS[0])
            except OSError as e:
                log.debug("Brailliant: HR_CAPS non riuscita: %s", e)
                return 0
            return celle_da_caps(caps, getattr(self._porta, "dim_scrittura", 0))
        self._porta.scrivi(pacchetto(MSG_INIT))
        self._porta.aspetta(TIMEOUT)
        return self._celle_init

    # --- scrittura ---

    def _manda(self, celle: list[int]) -> None:
        if self._hid:
            # Le HID HumanWare vogliono HidD_SetOutputReport: con WriteFile si bloccano o non ricevono.
            self._porta.imposta_rapporto_uscita(rapporto_celle(celle, self.celle))
        else:
            self._porta.scrivi(pacchetto_celle(celle))

    def _spegni(self) -> None:
        self._porta.chiudi()

    # --- lettura ---

    def _ricevi_seriale(self, b: bytes) -> None:
        if b != HEADER:
            log.debug("Brailliant: byte ignorato prima dell'inizio di un pacchetto: %r", b)
            return
        tipo = self._porta.leggi(1)
        lung = self._porta.leggi(1)
        if not tipo or not lung:
            log.debug("Brailliant: pacchetto tronco")
            return
        dati = self._porta.leggi(lung[0]) if lung[0] else b""
        self._pacchetto(tipo, dati)

    def _pacchetto(self, tipo: bytes, dati: bytes) -> None:
        if tipo == MSG_INIT_RESP:
            celle = celle_da_init(dati)
            if celle:
                self._celle_init = celle
        elif tipo == MSG_KEY_DOWN and dati:
            self._tasti.premuto(dati[0])
        elif tipo == MSG_KEY_UP and dati:
            self._manda_gesto(self._tasti.lasciato(dati[0]))
        else:
            log.debug("Brailliant: messaggio sconosciuto %r %r", tipo, dati)

    def _ricevi_hid(self, rapporto: bytes) -> None:
        rid = rapporto[0:1]
        if rid == HR_KEYS:
            self._manda_gesto(self._tasti.rapporto(tasti_hid(rapporto)))
        elif rid == HR_POWEROFF:
            log.info("Brailliant: la barra si spegne")
        else:
            log.debug("Brailliant: rapporto sconosciuto %s", rapporto.hex())

    def _manda_gesto(self, codici) -> None:
        if not codici:
            return
        nomi, celle = decodifica(codici)
        self._gesto(nomi, celle)
