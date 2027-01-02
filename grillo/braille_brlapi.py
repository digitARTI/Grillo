# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The fallback on BRLTTY: if BRLTTY runs on the PC (https://brltty.app), Grillo uses the bar through it.

BRLTTY knows about fifty families of bars, including ones Grillo cannot use on its own (old Focus,
HIMS, ALVA, Papenmeier, Seika...). It talks to its server, BrlAPI, with the protocol described
in BRLTTY's Programs/brlapi_protocol.h (version 8), written here in Python: no DLLs or compiled modules.
EXPERIMENTAL: tried with a fake server, not with a real BRLTTY.

The protocol: each packet is length (32 bits) + type (32 bits) + content, all in network order.
1. The server sends its version, the client its own; the server says how to authenticate (no key, or the
   key from BRLTTY's brlapi.key file), the client answers, the server confirms.
2. The client asks for the bar size and the driver name, then enters "tty mode" without a driver
   name: this way the keys arrive as BRLTTY commands, with the key maps BRLTTY has for each bar.
3. Cells are written as brlapi_writeDots does; keys arrive as 64-bit "k" packets.

On Windows the server is at \\\\.\\pipe\\BrlAPI0, on macOS at a local socket (SOCKETS); TCP is tried too, 127.0.0.1:4101.
"""

import ctypes
import glob
import logging
import os
import socket
import struct
import sys
import threading
import time
from ctypes import wintypes

from .braille_io import DisplayDriver

log = logging.getLogger("grillo.barra")

VERSION = 8
PIPE = r"\\.\pipe\BrlAPI0"
PORT = 4101
MAC = sys.platform == "darwin"
# On the Mac BRLTTY has no installer: where it is depends on who built it (by hand, MacPorts, Homebrew).
_PREFIXES = ("", "/usr/local", "/opt/local", "/opt/homebrew")
SOCKETS = ("/run/BrlAPI", *(f"{p}/var/{d}/BrlAPI" for p in _PREFIXES for d in ("run", "lib")))
KEYS = tuple(f"{p}/etc/brlapi.key" for p in _PREFIXES)
GREETING = 5.0    # seconds: a BRLTTY that takes the connection and says nothing must not hold the search for ever
P_VERSION, P_AUTH, P_NAME, P_SIZE = ord("v"), ord("a"), ord("n"), ord("s")
P_TTY, P_LEAVE_TTY, P_KEY, P_WRITE = ord("t"), ord("L"), ord("k"), ord("w")
P_ACK, P_ERROR, P_EXCEPTION = ord("A"), ord("e"), ord("E")
AUTH_NONE, AUTH_KEY = ord("N"), ord("K")
WF_REGION, WF_TEXT, WF_AND, WF_OR, WF_CURSOR, WF_CHARS = 0x02, 0x04, 0x08, 0x10, 0x20, 0x40

# The key codes (BRLTTY's brlapi_keycodes.h and brl_cmds.h).
TYPE_MASK, COMMAND_TYPE = 0xE0000000, 0x20000000
BLOCK_ROUTE, BLOCK_PASSKEY, BLOCK_PASSCHAR, BLOCK_PASSDOTS = 1, 0x20, 0x21, 0x22
# LNUP, LNDN, FWINLT, FWINRT and the variants that skip empty windows (FWINLTSKIP, FWINRTSKIP): many BRLTTY key
# maps use these to scroll.
COMMANDS = {1: "bilanciere_su", 2: "bilanciere_giu", 23: "indietro", 24: "avanti", 25: "indietro", 26: "avanti"}
BRL_KEYS = {0: "joystick_centro", 1: "tasto_tab", 2: "tasto_backspace", 3: "tasto_esc", 4: "joystick_sinistra",
             5: "joystick_destra", 6: "joystick_su", 7: "joystick_giu", 10: "tasto_inizio", 11: "tasto_fine",
             13: "tasto_canc"}   # BRL_KEY_*
SYMBOLS = {0xFF08: "tasto_backspace", 0xFF09: "tasto_tab", 0xFF0D: "joystick_centro", 0xFF1B: "tasto_esc",
           0xFF50: "tasto_inizio", 0xFF51: "joystick_sinistra", 0xFF52: "joystick_su", 0xFF53: "joystick_destra",
           0xFF54: "joystick_giu", 0xFF57: "tasto_fine", 0xFFFF: "tasto_canc"}   # BRLAPI_KEY_SYM_*
UNICODE = 0x1000000   # BRLAPI_KEY_SYM_UNICODE: the rest is a character


def packet(kind: int, data: bytes = b"") -> bytes:
    return struct.pack(">II", len(data), kind) + data


def typing(cells: list[int]) -> bytes:
    """The content of a "w" packet with these cells, as brlapi_writeDots does: a region from 1 for all the
    cells, the text as Unicode braille characters, AND masks at zero and OR with the dots, cursor off."""
    n = len(cells)
    text = "".join(chr(0x2800 + (c & 0xFF)) for c in cells).encode("utf-8")
    flag = WF_REGION | WF_TEXT | WF_AND | WF_OR | WF_CURSOR | WF_CHARS
    return (struct.pack(">I", flag) + struct.pack(">Ii", 1, -n) + struct.pack(">I", len(text)) + text
            + bytes(n) + bytes(c & 0xFF for c in cells) + struct.pack(">I", 0) + bytes([5]) + b"utf-8")


def tty(driver: str = "") -> bytes:
    """The content of "t": no terminal path (there is none on Windows) and the driver name; empty
    means BRLTTY commands, with its key maps."""
    name = driver.encode("ascii")
    return struct.pack(">I", 0) + bytes([len(name)]) + name


def key(code: int) -> tuple[frozenset[str], tuple[int, ...]] | None:
    """From a BrlAPI key code (64 bits) to Grillo's names and the routing cells; None if it is not
    needed (a BRLTTY command Grillo does not use, which stays in the log)."""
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


# --- the connection: the Windows pipe or TCP ---------------------------------------------

WRITING = 2.0   # seconds a BRLTTY that does not read is waited for, as on its pipe


class _Socket:
    def __init__(self, s: socket.socket):
        self._s = s
        # Only for the writes: a key is waited for as long as needed, on the same socket.
        whole = int(WRITING)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDTIMEO,
                     int(WRITING * 1000) if os.name == "nt"
                     else struct.pack("@ll", whole, int((WRITING - whole) * 1e6)))

    def limit(self, seconds: float | None) -> None:
        self._s.settimeout(seconds)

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
        """Frees at once whoever reads or writes: close() alone would leave them waiting."""
        try:
            self._s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self._s.close()
        except OSError:
            pass


class _Pipe:
    """BrlAPI's named pipe, with overlapped reads and writes: the thread waiting for a key does not block
    the one writing the cells."""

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
            if err != 231:   # ERROR_PIPE_BUSY: another instance is opening it, try again
                raise OSError(err, f"{name} not found: BRLTTY is not running")
            time.sleep(0.2)
        else:
            raise OSError(231, f"{name} is busy")
        self._h, self._hmod = hd, h
        self._in_progress = 0                 # operations started: close waits for them to finish
        self._lock = threading.Lock()

    def _do(self, function, buf, n: int, limit_ms: int | None = None) -> int:
        """An overlapped operation, waited for to the end (even if cancelled: the kernel writes into the buffer
        until it is done). limit_ms: beyond it, it is cancelled (a write that BRLTTY does not take)."""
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
        """Cancels what is in progress, waits for it to finish (one second at most), then closes."""
        with self._lock:
            handle, self._h = self._h, None
        if not handle:
            return
        self._k32.CancelIoEx(handle, None)
        end = time.monotonic() + 1.0
        while self._in_progress and time.monotonic() < end:
            time.sleep(0.01)
        self._k32.CloseHandle(handle)


def _local_socket() -> _Socket:
    """The server's socket on the Mac: the first folder where it answers."""
    for folder in SOCKETS:
        if not os.path.exists(f"{folder}/0"):
            continue
        s = socket.socket(socket.AF_UNIX)
        try:
            s.settimeout(0.5)
            s.connect(f"{folder}/0")
        except OSError as e:
            s.close()
            log.debug("BRLTTY at %s: %s", folder, e)
            continue
        s.settimeout(None)
        return _Socket(s)
    raise OSError("no BRLTTY socket: BRLTTY is not running")


def connect():
    """BRLTTY's server: the local pipe or socket, otherwise TCP. OSError if it is not there."""
    try:
        return _local_socket() if MAC else _Pipe(PIPE)
    except OSError as e:
        why = e
    except Exception as e:   # outside Windows: no pipe
        why = OSError(str(e))
    try:
        s = socket.create_connection(("127.0.0.1", PORT), timeout=0.5)
    except OSError:
        raise why
    s.settimeout(None)   # the limit was for connecting: afterwards keys are waited for as long as needed
    return _Socket(s)


def brlapi_key() -> bytes | None:
    """The BrlAPI key (brlapi.key) from BRLTTY's folder, if there is one."""
    places = [os.environ.get("BRLAPI_AUTH", "").removeprefix("keyfile:")]
    if MAC:
        places += KEYS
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
    """The bar BRLTTY holds: cells are written and keys read through its server."""

    NAME = "BRLTTY"

    def __init__(self, on_gesture, on_lost, blinks: bool = True, connection=None):
        super().__init__(on_gesture, on_lost, blinks)
        self._c = connection or connect()
        self._write_lock = threading.Lock()
        limit = getattr(self._c, "limit", lambda seconds: None)
        try:
            limit(GREETING)
            self._greet()
            limit(None)   # afterwards keys are waited for as long as needed
        except Exception:
            self._c.close()
            raise
        threading.Thread(target=self._read, name="barra-brltty-leggi", daemon=True).start()
        self._start()

    # --- protocol ---------------------------------------------------------------------------

    def _send_packet(self, kind: int, data: bytes = b"") -> None:
        with self._write_lock:
            self._c.write(packet(kind, data))

    def _receive(self) -> tuple[int, bytes]:
        long_length, kind = struct.unpack(">II", self._c.read(8))
        if long_length > 65536:
            raise ConnectionError(f"BRLTTY packet too long ({long_length})")
        return kind, self._c.read(long_length) if long_length else b""

    def _wait_for(self, expected: int) -> bytes:
        while True:
            kind, data = self._receive()
            if kind == expected:
                return data
            if kind in (P_ERROR, P_EXCEPTION):
                code = struct.unpack(">I", data[:4])[0] if len(data) >= 4 else -1
                raise OSError(f"BRLTTY answers with an error ({code})")
            log.debug("BRLTTY: packet %c ignored while waiting for %c", kind & 0xFF, expected)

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
                    continue   # key refused: like BRLTTY's client, the next mode is tried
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
        log.info("BRLTTY: protocol %d, driver %s, %d cells by %d rows", version, driver or "?", x, y)

    # --- DisplayDriver --------------------------------------------------------------------------

    def _send(self, cells: list[int]) -> None:
        self._send_packet(P_WRITE, typing(cells))

    def _turn_off(self) -> None:
        # A write that BRLTTY does not take is not waited for: closing the connection gives the bar back all the same.
        if self._write_lock.acquire(timeout=0.1):
            try:
                self._c.write(packet(P_LEAVE_TTY))   # the bar goes back to BRLTTY
            except Exception:
                pass
            finally:
                self._write_lock.release()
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
                        log.info("BRLTTY: key %08X%08X has no meaning for Grillo", top, low)
                    else:
                        self._gesture(*g)
                elif kind in (P_ERROR, P_EXCEPTION):
                    log.warning("BRLTTY: error %s", data[:16].hex())
        except Exception as e:
            if not self._closed:
                log.warning("BRLTTY: connection lost (%s)", e)
                self._lost()
