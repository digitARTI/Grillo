# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Il ripiego su BRLTTY: se sul PC gira BRLTTY (https://brltty.app), Grillo usa la barra attraverso di lui.

BRLTTY conosce una cinquantina di famiglie di barre, anche quelle che Grillo non sa usare da solo (Focus
vecchie, HIMS, ALVA, Papenmeier, Seika...). Si parla con il suo server, BrlAPI, con il protocollo descritto
in Programs/brlapi_protocol.h di BRLTTY (versione 8), scritto qui in Python: niente DLL né moduli compilati.
SPERIMENTALE: provato con un server finto, non con BRLTTY vero.

Il protocollo: ogni pacchetto è lunghezza (32 bit) + tipo (32 bit) + contenuto, tutto in ordine di rete.
1. Il server manda la sua versione, il client la sua; il server dice come autenticarsi (nessuna chiave, o la
   chiave del file brlapi.key di BRLTTY), il client risponde, il server conferma.
2. Il client chiede le dimensioni della barra e il nome del driver, poi entra in «modalità tty» senza nome di
   driver: così i tasti arrivano come comandi di BRLTTY, con le mappe di tasti che BRLTTY ha per ogni barra.
3. Le celle si scrivono come fa brlapi_writeDots; i tasti arrivano come pacchetti «k» da 64 bit.

Su Windows il server si trova in \\\\.\\pipe\\BrlAPI0 (si prova anche TCP, 127.0.0.1:4101).
"""

import ctypes
import glob
import logging
import os
import socket
import struct
import threading
import time
from ctypes import wintypes

from .braille_io import DriverBarra

log = logging.getLogger("grillo.barra")

VERSIONE = 8
PIPE = r"\\.\pipe\BrlAPI0"
PORTA = 4101
P_VERSIONE, P_AUTH, P_NOME, P_DIMENSIONI = ord("v"), ord("a"), ord("n"), ord("s")
P_TTY, P_LASCIA_TTY, P_TASTO, P_SCRIVI = ord("t"), ord("L"), ord("k"), ord("w")
P_ACK, P_ERRORE, P_ECCEZIONE = ord("A"), ord("e"), ord("E")
AUTH_NESSUNA, AUTH_CHIAVE = ord("N"), ord("K")
WF_REGIONE, WF_TESTO, WF_AND, WF_OR, WF_CURSORE, WF_CARATTERI = 0x02, 0x04, 0x08, 0x10, 0x20, 0x40

# I codici dei tasti (brlapi_keycodes.h e brl_cmds.h di BRLTTY).
TIPO_MASCHERA, TIPO_COMANDO = 0xE0000000, 0x20000000
BLOCCO_ROUTE, BLOCCO_PASSKEY, BLOCCO_PASSCHAR, BLOCCO_PASSDOTS = 1, 0x20, 0x21, 0x22
# LNUP, LNDN, FWINLT, FWINRT e le varianti che saltano le finestre vuote (FWINLTSKIP, FWINRTSKIP): molte mappe di
# tasti di BRLTTY usano queste per scorrere.
COMANDI = {1: "bilanciere_su", 2: "bilanciere_giu", 23: "indietro", 24: "avanti", 25: "indietro", 26: "avanti"}
TASTI_BRL = {0: "joystick_centro", 1: "tasto_tab", 2: "tasto_backspace", 3: "tasto_esc", 4: "joystick_sinistra",
             5: "joystick_destra", 6: "joystick_su", 7: "joystick_giu", 10: "tasto_inizio", 11: "tasto_fine",
             13: "tasto_canc"}   # BRL_KEY_*
SIMBOLI = {0xFF08: "tasto_backspace", 0xFF09: "tasto_tab", 0xFF0D: "joystick_centro", 0xFF1B: "tasto_esc",
           0xFF50: "tasto_inizio", 0xFF51: "joystick_sinistra", 0xFF52: "joystick_su", 0xFF53: "joystick_destra",
           0xFF54: "joystick_giu", 0xFF57: "tasto_fine", 0xFFFF: "tasto_canc"}   # BRLAPI_KEY_SYM_*
UNICODE = 0x1000000   # BRLAPI_KEY_SYM_UNICODE: il resto è un carattere


def pacchetto(tipo: int, dati: bytes = b"") -> bytes:
    return struct.pack(">II", len(dati), tipo) + dati


def scrittura(celle: list[int]) -> bytes:
    """Il contenuto di un pacchetto «w» con queste celle, come brlapi_writeDots: regione da 1 per tutte le
    celle, il testo come caratteri braille Unicode, maschere AND a zero e OR con i punti, cursore spento."""
    n = len(celle)
    testo = "".join(chr(0x2800 + (c & 0xFF)) for c in celle).encode("utf-8")
    flag = WF_REGIONE | WF_TESTO | WF_AND | WF_OR | WF_CURSORE | WF_CARATTERI
    return (struct.pack(">I", flag) + struct.pack(">Ii", 1, -n) + struct.pack(">I", len(testo)) + testo
            + bytes(n) + bytes(c & 0xFF for c in celle) + struct.pack(">I", 0) + bytes([5]) + b"utf-8")


def tty(driver: str = "") -> bytes:
    """Il contenuto di «t»: nessun percorso di terminale (su Windows non c'è) e il nome del driver; vuoto
    vuol dire comandi di BRLTTY, con le sue mappe di tasti."""
    nome = driver.encode("ascii")
    return struct.pack(">I", 0) + bytes([len(nome)]) + nome


def tasto(codice: int) -> tuple[frozenset[str], tuple[int, ...]] | None:
    """Da un codice di tasto BrlAPI (64 bit) ai nomi di Grillo e alle celle di instradamento; None se non
    serve (un comando di BRLTTY che Grillo non usa, che resta nel diario)."""
    basso = codice & 0xFFFFFFFF
    if basso & TIPO_MASCHERA == TIPO_COMANDO:
        blocco, arg = (basso >> 16) & 0x1FFF, basso & 0xFFFF
        if blocco == 0:
            nome = COMANDI.get(arg)
            return (frozenset({nome}), ()) if nome else None
        if blocco == BLOCCO_ROUTE:
            return frozenset(), (arg,)
        if blocco == BLOCCO_PASSDOTS:
            nomi = {f"punto{i + 1}" for i in range(8) if arg >> i & 1}
            if arg & 0x100:
                nomi.add("spazio")
            return frozenset(nomi), ()
        if blocco == BLOCCO_PASSKEY:
            nome = TASTI_BRL.get(arg)
            return (frozenset({nome}), ()) if nome else None
        if blocco == BLOCCO_PASSCHAR:
            return frozenset({f"carattere:{chr(arg)}"}), ()
        return None
    simbolo = basso & 0x1FFFFFFF
    if simbolo in SIMBOLI:
        return frozenset({SIMBOLI[simbolo]}), ()
    if simbolo & UNICODE or 0x20 <= simbolo < 0x100:
        valore = simbolo & (UNICODE - 1)
        if valore > 0x10FFFF:
            return None
        carattere = chr(valore)
        return (frozenset({"spazio"}), ()) if carattere == " " else (frozenset({f"carattere:{carattere}"}), ())
    return None


# --- il collegamento: la pipe di Windows o TCP ---------------------------------------------

class _Socket:
    def __init__(self, s: socket.socket):
        self._s = s

    def leggi(self, n: int) -> bytes:
        dati = b""
        while len(dati) < n:
            pezzo = self._s.recv(n - len(dati))
            if not pezzo:
                raise ConnectionError("BRLTTY ha chiuso il collegamento")
            dati += pezzo
        return dati

    def scrivi(self, dati: bytes) -> None:
        self._s.sendall(dati)

    def chiudi(self) -> None:
        try:
            self._s.close()
        except OSError:
            pass


class _Pipa:
    """La named pipe di BrlAPI, con letture e scritture sovrapposte: il thread che aspetta un tasto non blocca
    quello che scrive le celle."""

    def __init__(self, nome: str):
        from . import braille_hid as h

        _, _, k32 = h._win()
        self._k32, self._h = k32, None
        for _ in range(3):
            hd = k32.CreateFileW(nome, h._GENERIC_READ | h._GENERIC_WRITE, 0, None, h._OPEN_EXISTING, h._SOVRAPPOSTO,
                                 None)
            err = ctypes.get_last_error()
            if hd and hd != h._INVALIDO:
                break
            if err != 231:   # ERROR_PIPE_BUSY: un'altra istanza la sta aprendo, si riprova
                raise OSError(err, f"{nome} non c'è: BRLTTY non è in esecuzione")
            time.sleep(0.2)
        else:
            raise OSError(231, f"{nome} è occupata")
        self._h, self._hmod = hd, h
        self._in_corso = 0                 # operazioni avviate: chiudi aspetta che finiscano
        self._blocco = threading.Lock()

    def _fai(self, funzione, buf, n: int, limite_ms: int | None = None) -> int:
        """Un'operazione sovrapposta, aspettata fino in fondo (anche se annullata: il kernel scrive nel buffer
        finché non ha finito). limite_ms: oltre, si annulla (una scrittura che BRLTTY non prende)."""
        h, k32 = self._hmod, self._k32
        with self._blocco:
            if self._h is None:
                raise ConnectionError("pipe di BRLTTY chiusa")
            self._in_corso += 1
            handle = self._h
        evento = k32.CreateEventW(None, True, False, None)
        try:
            ov = h._OVERLAPPED(hEvent=evento)
            fatti = wintypes.DWORD()
            if not funzione(handle, buf, n, None, ctypes.byref(ov)):
                err = ctypes.get_last_error()
                if err != h._IN_CORSO:
                    raise ConnectionError(f"pipe di BRLTTY: errore {err}")
                if limite_ms is not None and k32.WaitForSingleObject(evento, limite_ms) == h._ATTESA_SCADUTA:
                    k32.CancelIoEx(handle, ctypes.byref(ov))
            if not k32.GetOverlappedResult(handle, ctypes.byref(ov), ctypes.byref(fatti), True):
                raise ConnectionError(f"pipe di BRLTTY: errore {ctypes.get_last_error()}")
            return fatti.value
        finally:
            k32.CloseHandle(evento)
            with self._blocco:
                self._in_corso -= 1

    def leggi(self, n: int) -> bytes:
        dati = b""
        while len(dati) < n:
            buf = (ctypes.c_ubyte * (n - len(dati)))()
            letti = self._fai(self._k32.ReadFile, buf, n - len(dati))
            if not letti:
                raise ConnectionError("BRLTTY ha chiuso il collegamento")
            dati += bytes(buf[:letti])
        return dati

    def scrivi(self, dati: bytes) -> None:
        buf = (ctypes.c_ubyte * len(dati)).from_buffer_copy(dati)
        if self._fai(self._k32.WriteFile, buf, len(dati), limite_ms=2000) < len(dati):
            raise ConnectionError("BRLTTY non prende quello che si scrive")

    def chiudi(self) -> None:
        """Annulla quello che è in corso, aspetta che finisca (al massimo un secondo), poi chiude."""
        with self._blocco:
            handle, self._h = self._h, None
        if not handle:
            return
        self._k32.CancelIoEx(handle, None)
        fine = time.monotonic() + 1.0
        while self._in_corso and time.monotonic() < fine:
            time.sleep(0.01)
        self._k32.CloseHandle(handle)


def collega():
    """Il server di BRLTTY: la pipe locale, se no TCP. OSError se non c'è."""
    try:
        return _Pipa(PIPE)
    except OSError as e:
        perche = e
    except Exception as e:   # fuori da Windows: niente pipe
        perche = OSError(str(e))
    try:
        s = socket.create_connection(("127.0.0.1", PORTA), timeout=0.5)
    except OSError:
        raise perche
    s.settimeout(None)   # il limite valeva per collegarsi: poi si aspettano i tasti quanto serve
    return _Socket(s)


def chiave() -> bytes | None:
    """La chiave di BrlAPI (brlapi.key) dalla cartella di BRLTTY, se c'è."""
    posti = [os.environ.get("BRLAPI_AUTH", "").removeprefix("keyfile:")]
    for base in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", ""),
                 os.environ.get("ProgramData", ""), "C:\\"):
        if base:
            posti += glob.glob(os.path.join(base, "brltty*", "etc", "brlapi.key"))
            posti += glob.glob(os.path.join(base, "brltty*", "brlapi.key"))
    for p in posti:
        try:
            if p and os.path.isfile(p):
                with open(p, "rb") as f:
                    return f.read()
        except OSError:
            continue
    return None


class Driver(DriverBarra):
    """La barra che BRLTTY tiene: si scrive e si leggono i tasti attraverso il suo server."""

    NOME = "BRLTTY"

    def __init__(self, su_gesto, su_persa, lampeggia: bool = True, collegamento=None):
        super().__init__(su_gesto, su_persa, lampeggia)
        self._c = collegamento or collega()
        self._blocco_scrivi = threading.Lock()
        try:
            self._saluta()
        except Exception:
            self._c.chiudi()
            raise
        threading.Thread(target=self._leggi, name="barra-brltty-leggi", daemon=True).start()
        self._parti()

    # --- protocollo ---------------------------------------------------------------------------

    def _manda_pacchetto(self, tipo: int, dati: bytes = b"") -> None:
        with self._blocco_scrivi:
            self._c.scrivi(pacchetto(tipo, dati))

    def _ricevi(self) -> tuple[int, bytes]:
        lungo, tipo = struct.unpack(">II", self._c.leggi(8))
        if lungo > 65536:
            raise ConnectionError(f"pacchetto di BRLTTY troppo lungo ({lungo})")
        return tipo, self._c.leggi(lungo) if lungo else b""

    def _aspetta(self, atteso: int) -> bytes:
        while True:
            tipo, dati = self._ricevi()
            if tipo == atteso:
                return dati
            if tipo in (P_ERRORE, P_ECCEZIONE):
                codice = struct.unpack(">I", dati[:4])[0] if len(dati) >= 4 else -1
                raise OSError(f"BRLTTY risponde con un errore ({codice})")
            log.debug("BRLTTY: pacchetto %c ignorato in attesa di %c", tipo & 0xFF, atteso)

    def _saluta(self) -> None:
        versione = struct.unpack(">I", self._aspetta(P_VERSIONE)[:4])[0]
        if versione < VERSIONE:
            raise OSError(f"BRLTTY parla il protocollo {versione}: serve almeno l'{VERSIONE}")
        self._manda_pacchetto(P_VERSIONE, struct.pack(">I", VERSIONE))
        tipi = self._aspetta(P_AUTH)
        modi = [struct.unpack(">I", tipi[i:i + 4])[0] for i in range(0, len(tipi) - 3, 4)]
        fatto = False
        for modo in modi:
            if modo == AUTH_NESSUNA:
                fatto = True
                break
            if modo == AUTH_CHIAVE:
                k = chiave()
                if k is None:
                    continue
                self._manda_pacchetto(P_AUTH, struct.pack(">I", AUTH_CHIAVE) + k)
                try:
                    self._aspetta(P_ACK)
                except OSError:
                    continue   # chiave rifiutata: come il client di BRLTTY, si prova il modo dopo
                fatto = True
                break
        if not fatto:
            raise OSError("BRLTTY vuole una chiave (brlapi.key) che Grillo non trova")
        self._manda_pacchetto(P_DIMENSIONI)
        x, y = struct.unpack(">II", self._aspetta(P_DIMENSIONI)[:8])
        if not x:
            raise OSError("BRLTTY non ha una barra collegata")
        self._manda_pacchetto(P_NOME)
        driver = self._aspetta(P_NOME).split(b"\0", 1)[0].decode("ascii", "replace")
        self._manda_pacchetto(P_TTY, tty())
        self._aspetta(P_ACK)
        self.righe, self.celle = max(1, y), x * max(1, y)
        self.nome = f"BRLTTY ({driver})" if driver else "BRLTTY"
        log.info("BRLTTY: protocollo %d, driver %s, %d celle per %d righe", versione, driver or "?", x, y)

    # --- DriverBarra --------------------------------------------------------------------------

    def _manda(self, celle: list[int]) -> None:
        self._manda_pacchetto(P_SCRIVI, scrittura(celle))

    def _spegni(self) -> None:
        try:
            self._manda_pacchetto(P_LASCIA_TTY)   # la barra torna a BRLTTY
        except Exception:
            pass
        self._c.chiudi()

    def _leggi(self) -> None:
        try:
            while not self._chiuso:
                tipo, dati = self._ricevi()
                if tipo == P_TASTO and len(dati) >= 8:
                    alto, basso = struct.unpack(">II", dati[:8])
                    try:
                        g = tasto((alto << 32) | basso)
                    except Exception:
                        g = None
                    if g is None:
                        log.info("BRLTTY: tasto %08X%08X senza significato per Grillo", alto, basso)
                    else:
                        self._gesto(*g)
                elif tipo in (P_ERRORE, P_ECCEZIONE):
                    log.warning("BRLTTY: errore %s", dati[:16].hex())
        except Exception as e:
            if not self._chiuso:
                log.warning("BRLTTY: collegamento perso (%s)", e)
                self._persa()
