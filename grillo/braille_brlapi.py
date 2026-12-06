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

from .braille_io import DisplayDriver

log = logging.getLogger("grillo.barra")

VERSION = 8
PIPE = r"\\.\pipe\BrlAPI0"
PORT = 4101
P_VERSION, P_AUTH, P_NAME, P_SIZE = ord("v"), ord("a"), ord("n"), ord("s")
P_TTY, P_LEAVE_TTY, P_KEY, P_WRITE = ord("t"), ord("L"), ord("k"), ord("w")
P_ACK, P_ERROR, P_EXCEPTION = ord("A"), ord("e"), ord("E")
AUTH_NONE, AUTH_KEY = ord("N"), ord("K")
WF_REGION, WF_TEXT, WF_AND, WF_OR, WF_CURSOR, WF_CHARS = 0x02, 0x04, 0x08, 0x10, 0x20, 0x40

# I codici dei tasti (brlapi_keycodes.h e brl_cmds.h di BRLTTY).
TYPE_MASK, COMMAND_TYPE = 0xE0000000, 0x20000000
BLOCK_ROUTE, BLOCK_PASSKEY, BLOCK_PASSCHAR, BLOCK_PASSDOTS = 1, 0x20, 0x21, 0x22
# LNUP, LNDN, FWINLT, FWINRT e le varianti che saltano le finestre vuote (FWINLTSKIP, FWINRTSKIP): molte mappe di
# tasti di BRLTTY usano queste per scorrere.
COMMANDS = {1: "bilanciere_su", 2: "bilanciere_giu", 23: "indietro", 24: "avanti", 25: "indietro", 26: "avanti"}
BRL_KEYS = {0: "joystick_centro", 1: "tasto_tab", 2: "tasto_backspace", 3: "tasto_esc", 4: "joystick_sinistra",
             5: "joystick_destra", 6: "joystick_su", 7: "joystick_giu", 10: "tasto_inizio", 11: "tasto_fine",
             13: "tasto_canc"}   # BRL_KEY_*
SYMBOLS = {0xFF08: "tasto_backspace", 0xFF09: "tasto_tab", 0xFF0D: "joystick_centro", 0xFF1B: "tasto_esc",
           0xFF50: "tasto_inizio", 0xFF51: "joystick_sinistra", 0xFF52: "joystick_su", 0xFF53: "joystick_destra",
           0xFF54: "joystick_giu", 0xFF57: "tasto_fine", 0xFFFF: "tasto_canc"}   # BRLAPI_KEY_SYM_*
UNICODE = 0x1000000   # BRLAPI_KEY_SYM_UNICODE: il resto è un carattere


def packet(kind: int, data: bytes = b"") -> bytes:
    return struct.pack(">II", len(data), kind) + data


def typing(cells: list[int]) -> bytes:
    """Il contenuto di un pacchetto «w» con queste celle, come brlapi_writeDots: regione da 1 per tutte le
    celle, il testo come caratteri braille Unicode, maschere AND a zero e OR con i punti, cursore spento."""
    n = len(cells)
    text = "".join(chr(0x2800 + (c & 0xFF)) for c in cells).encode("utf-8")
    flag = WF_REGION | WF_TEXT | WF_AND | WF_OR | WF_CURSOR | WF_CHARS
    return (struct.pack(">I", flag) + struct.pack(">Ii", 1, -n) + struct.pack(">I", len(text)) + text
            + bytes(n) + bytes(c & 0xFF for c in cells) + struct.pack(">I", 0) + bytes([5]) + b"utf-8")


def tty(driver: str = "") -> bytes:
    """Il contenuto di «t»: nessun percorso di terminale (su Windows non c'è) e il nome del driver; vuoto
    vuol dire comandi di BRLTTY, con le sue mappe di tasti."""
    name = driver.encode("ascii")
    return struct.pack(">I", 0) + bytes([len(name)]) + name


def key(code: int) -> tuple[frozenset[str], tuple[int, ...]] | None:
    """Da un codice di tasto BrlAPI (64 bit) ai nomi di Grillo e alle celle di instradamento; None se non
    serve (un comando di BRLTTY che Grillo non usa, che resta nel diario)."""
    low = code & 0xFFFFFFFF
    if low & TYPE_MASK == COMMAND_TYPE:
        lock, arg = (low >> 16) & 0x1FFF, low & 0xFFFF
        if lock == 0:
            name = COMMANDS.get(arg)
            return (frozenset({name}), ()) if name else None
        if lock == BLOCK_ROUTE:
            return frozenset(), (arg,)
        if lock == BLOCK_PASSDOTS:
            names = {f"punto{i + 1}" for i in range(8) if arg >> i & 1}
            if arg & 0x100:
                names.add("spazio")
            return frozenset(names), ()
        if lock == BLOCK_PASSKEY:
            name = BRL_KEYS.get(arg)
            return (frozenset({name}), ()) if name else None
        if lock == BLOCK_PASSCHAR:
            return frozenset({f"carattere:{chr(arg)}"}), ()
        return None
    symbol = low & 0x1FFFFFFF
    if symbol in SYMBOLS:
        return frozenset({SYMBOLS[symbol]}), ()
    if symbol & UNICODE or 0x20 <= symbol < 0x100:
        value = symbol & (UNICODE - 1)
        if value > 0x10FFFF:
            return None
        character = chr(value)
        return (frozenset({"spazio"}), ()) if character == " " else (frozenset({f"carattere:{character}"}), ())
    return None


# --- il collegamento: la pipe di Windows o TCP ---------------------------------------------

class _Socket:
    def __init__(self, s: socket.socket):
        self._s = s

    def read(self, n: int) -> bytes:
        data = b""
        while len(data) < n:
            chunk = self._s.recv(n - len(data))
            if not chunk:
                raise ConnectionError("BRLTTY closed the connection")
            data += chunk
        return data

    def write(self, data: bytes) -> None:
        self._s.sendall(data)

    def close(self) -> None:
        try:
            self._s.close()
        except OSError:
            pass


class _Pipe:
    """La named pipe di BrlAPI, con letture e scritture sovrapposte: il thread che aspetta un tasto non blocca
    quello che scrive le celle."""

    def __init__(self, name: str):
        from . import braille_hid as h

        __, __, k32 = h._win()
        self._k32, self._h = k32, None
        for __ in range(3):
            hd = k32.CreateFileW(name, h._GENERIC_READ | h._GENERIC_WRITE, 0, None, h._OPEN_EXISTING, h._OVERLAPPED_FLAG,
                                 None)
            err = ctypes.get_last_error()
            if hd and hd != h._INVALID:
                break
            if err != 231:   # ERROR_PIPE_BUSY: un'altra istanza la sta aprendo, si riprova
                raise OSError(err, f"{name} not found: BRLTTY is not running")
            time.sleep(0.2)
        else:
            raise OSError(231, f"{name} is busy")
        self._h, self._hmod = hd, h
        self._in_progress = 0                 # operazioni avviate: chiudi aspetta che finiscano
        self._lock = threading.Lock()

    def _do(self, function, buf, n: int, limit_ms: int | None = None) -> int:
        """Un'operazione sovrapposta, aspettata fino in fondo (anche se annullata: il kernel scrive nel buffer
        finché non ha finito). limite_ms: oltre, si annulla (una scrittura che BRLTTY non prende)."""
        h, k32 = self._hmod, self._k32
        with self._lock:
            if self._h is None:
                raise ConnectionError("BRLTTY pipe closed")
            self._in_progress += 1
            handle = self._h
        event = k32.CreateEventW(None, True, False, None)
        try:
            ov = h._OVERLAPPED(hEvent=event)
            done = wintypes.DWORD()
            if not function(handle, buf, n, None, ctypes.byref(ov)):
                err = ctypes.get_last_error()
                if err != h._IN_PROGRESS:
                    raise ConnectionError(f"BRLTTY pipe: error {err}")
                if limit_ms is not None and k32.WaitForSingleObject(event, limit_ms) == h._WAIT_TIMEOUT:
                    k32.CancelIoEx(handle, ctypes.byref(ov))
            if not k32.GetOverlappedResult(handle, ctypes.byref(ov), ctypes.byref(done), True):
                raise ConnectionError(f"BRLTTY pipe: error {ctypes.get_last_error()}")
            return done.value
        finally:
            k32.CloseHandle(event)
            with self._lock:
                self._in_progress -= 1

    def read(self, n: int) -> bytes:
        data = b""
        while len(data) < n:
            buf = (ctypes.c_ubyte * (n - len(data)))()
            read_back = self._do(self._k32.ReadFile, buf, n - len(data))
            if not read_back:
                raise ConnectionError("BRLTTY closed the connection")
            data += bytes(buf[:read_back])
        return data

    def write(self, data: bytes) -> None:
        buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
        if self._do(self._k32.WriteFile, buf, len(data), limit_ms=2000) < len(data):
            raise ConnectionError("BRLTTY does not accept what is written")

    def close(self) -> None:
        """Annulla quello che è in corso, aspetta che finisca (al massimo un secondo), poi chiude."""
        with self._lock:
            handle, self._h = self._h, None
        if not handle:
            return
        self._k32.CancelIoEx(handle, None)
        end = time.monotonic() + 1.0
        while self._in_progress and time.monotonic() < end:
            time.sleep(0.01)
        self._k32.CloseHandle(handle)


def connect():
    """Il server di BRLTTY: la pipe locale, se no TCP. OSError se non c'è."""
    try:
        return _Pipe(PIPE)
    except OSError as e:
        why = e
    except Exception as e:   # fuori da Windows: niente pipe
        why = OSError(str(e))
    try:
        s = socket.create_connection(("127.0.0.1", PORT), timeout=0.5)
    except OSError:
        raise why
    s.settimeout(None)   # il limite valeva per collegarsi: poi si aspettano i tasti quanto serve
    return _Socket(s)


def brlapi_key() -> bytes | None:
    """La chiave di BrlAPI (brlapi.key) dalla cartella di BRLTTY, se c'è."""
    places = [os.environ.get("BRLAPI_AUTH", "").removeprefix("keyfile:")]
    for base in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", ""),
                 os.environ.get("ProgramData", ""), "C:\\"):
        if base:
            places += glob.glob(os.path.join(base, "brltty*", "etc", "brlapi.key"))
            places += glob.glob(os.path.join(base, "brltty*", "brlapi.key"))
    for p in places:
        try:
            if p and os.path.isfile(p):
                with open(p, "rb") as f:
                    return f.read()
        except OSError:
            continue
    return None


class Driver(DisplayDriver):
    """La barra che BRLTTY tiene: si scrive e si leggono i tasti attraverso il suo server."""

    NAME = "BRLTTY"

    def __init__(self, on_gesture, on_lost, blinks: bool = True, connection=None):
        super().__init__(on_gesture, on_lost, blinks)
        self._c = connection or connect()
        self._write_lock = threading.Lock()
        try:
            self._greet()
        except Exception:
            self._c.close()
            raise
        threading.Thread(target=self._read, name="barra-brltty-leggi", daemon=True).start()
        self._start()

    # --- protocollo ---------------------------------------------------------------------------

    def _send_packet(self, kind: int, data: bytes = b"") -> None:
        with self._write_lock:
            self._c.write(packet(kind, data))

    def _receive(self) -> tuple[int, bytes]:
        long_length, kind = struct.unpack(">II", self._c.read(8))
        if long_length > 65536:
            raise ConnectionError(f"pacchetto di BRLTTY troppo lungo ({long_length})")
        return kind, self._c.read(long_length) if long_length else b""

    def _wait_for(self, expected: int) -> bytes:
        while True:
            kind, data = self._receive()
            if kind == expected:
                return data
            if kind in (P_ERROR, P_EXCEPTION):
                code = struct.unpack(">I", data[:4])[0] if len(data) >= 4 else -1
                raise OSError(f"BRLTTY answers with an error ({code})")
            log.debug("BRLTTY: pacchetto %c ignorato in attesa di %c", kind & 0xFF, expected)

    def _greet(self) -> None:
        version = struct.unpack(">I", self._wait_for(P_VERSION)[:4])[0]
        if version < VERSION:
            raise OSError(f"BRLTTY speaks protocol {version}: at least {VERSION} is needed")
        self._send_packet(P_VERSION, struct.pack(">I", VERSION))
        types = self._wait_for(P_AUTH)
        modes = [struct.unpack(">I", types[i:i + 4])[0] for i in range(0, len(types) - 3, 4)]
        done = False
        for mode in modes:
            if mode == AUTH_NONE:
                done = True
                break
            if mode == AUTH_KEY:
                k = brlapi_key()
                if k is None:
                    continue
                self._send_packet(P_AUTH, struct.pack(">I", AUTH_KEY) + k)
                try:
                    self._wait_for(P_ACK)
                except OSError:
                    continue   # chiave rifiutata: come il client di BRLTTY, si prova il modo dopo
                done = True
                break
        if not done:
            raise OSError("BRLTTY wants a key (brlapi.key) that Grillo cannot find")
        self._send_packet(P_SIZE)
        x, y = struct.unpack(">II", self._wait_for(P_SIZE)[:8])
        if not x:
            raise OSError("BRLTTY has no display connected")
        self._send_packet(P_NAME)
        driver = self._wait_for(P_NAME).split(b"\0", 1)[0].decode("ascii", "replace")
        self._send_packet(P_TTY, tty())
        self._wait_for(P_ACK)
        self.lines, self.cells = max(1, y), x * max(1, y)
        self.name = f"BRLTTY ({driver})" if driver else "BRLTTY"
        log.info("BRLTTY: protocollo %d, driver %s, %d celle per %d righe", version, driver or "?", x, y)

    # --- DriverBarra --------------------------------------------------------------------------

    def _send(self, cells: list[int]) -> None:
        self._send_packet(P_WRITE, typing(cells))

    def _turn_off(self) -> None:
        try:
            self._send_packet(P_LEAVE_TTY)   # la barra torna a BRLTTY
        except Exception:
            pass
        self._c.close()

    def _read(self) -> None:
        try:
            while not self._closed:
                kind, data = self._receive()
                if kind == P_KEY and len(data) >= 8:
                    top, low = struct.unpack(">II", data[:8])
                    try:
                        g = key((top << 32) | low)
                    except Exception:
                        g = None
                    if g is None:
                        log.info("BRLTTY: tasto %08X%08X senza significato per Grillo", top, low)
                    else:
                        self._gesture(*g)
                elif kind in (P_ERROR, P_EXCEPTION):
                    log.warning("BRLTTY: errore %s", data[:16].hex())
        except Exception as e:
            if not self._closed:
                log.warning("BRLTTY: collegamento perso (%s)", e)
                self._lost()
