# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Collegamento USB seriale con l'ESP32 (display di Grillo).

Protocollo: una riga JSON per messaggio, 115200 baud. Le righe che non sono
JSON (log dell'ESP32) vengono ignorate.

PC -> ESP32
  {"t":"state","s":"idle|listening|thinking|speaking|confirm|error","msg":"...","icon":"..."}
                                   icon: mic speaker check (verdi), dots gear question (gialle),
                                   alert cross (rosse); msg si vede solo nella conferma
  {"t":"text","role":"user|grillo","msg":"..."}
  {"t":"level","v":0-100}          livello del microfono o della voce, per animare la sfera
  {"t":"ping","time":"HH:MM","cpu":12,"ram":45}   ogni 3 s

ESP32 -> PC
  {"t":"hello","fw":"grillo","ver":"..."}
  {"t":"talk","s":"down|up"}       tieni premuto per parlare
  {"t":"confirm","v":true|false}   conferma o annulla un'azione rischiosa
  {"t":"cancel"}                   interrompe la risposta in corso
"""

import ctypes
import json
import logging
import threading
import time
import winreg
from typing import Callable

import psutil
import serial
from serial.tools import list_ports

log = logging.getLogger("grillo.device")

# Chip USB-seriale tipici delle schede ESP32: CH340, CP210x, CH9102, FTDI.
_USB_IDS = {(0x1A86, 0x7523), (0x1A86, 0x55D4), (0x10C4, 0xEA60), (0x0403, 0x6001)}
HELLO = b'"fw":"grillo"'  # nel saluto che il firmware manda ogni 2 s finché il PC tace


def candidate_ports() -> list[str]:
    """Le porte COM con un chip USB-seriale da scheda ESP32 (non per forza quella di Grillo)."""
    return sorted(p.device for p in list_ports.comports() if (p.vid, p.pid) in _USB_IDS)


def find_port() -> str | None:
    ports = candidate_ports()
    return ports[0] if ports else None


def usb_problems() -> list[int]:
    """Le schede USB-seriale attaccate, ognuna con il suo codice problema di Windows:
    0 se funziona, 28 se manca il driver (allora non compare nessuna porta COM)."""
    cfgmgr = ctypes.WinDLL("cfgmgr32")
    found = []
    for vid, pid in _USB_IDS:
        name = f"VID_{vid:04X}&PID_{pid:04X}"
        try:
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Enum\USB\{name}")
        except OSError:
            continue  # mai attaccata a questo PC
        with key:
            for i in range(64):
                try:
                    instance = winreg.EnumKey(key, i)
                except OSError:
                    break
                node, status, problem = ctypes.c_uint32(), ctypes.c_ulong(), ctypes.c_ulong()
                # Senza flag trova solo i dispositivi attaccati adesso.
                if cfgmgr.CM_Locate_DevNodeW(ctypes.byref(node), ctypes.c_wchar_p(rf"USB\{name}\{instance}"), 0):
                    continue
                if not cfgmgr.CM_Get_DevNode_Status(ctypes.byref(status), ctypes.byref(problem), node, 0):
                    found.append(problem.value if status.value & 0x400 else 0)  # DN_HAS_PROBLEM
    return found


class Device:
    def __init__(self, port: str, on_event: Callable[[dict], None],
                 on_link: Callable[[bool], None] | None = None):
        self._wanted = port
        self._on_event = on_event
        self._on_link = on_link  # True quando la scheda si collega, False quando si scollega
        self.port: str | None = None
        self._ser: serial.Serial | None = None
        self._lock = threading.Lock()
        self._last_level = 0.0
        self._last_state: dict | None = None
        threading.Thread(target=self._run, daemon=True).start()
        threading.Thread(target=self._heartbeat, daemon=True).start()

    @property
    def connected(self) -> bool:
        return self._ser is not None

    def state(self, s: str, msg: str = "", icon: str = "") -> None:
        self._last_state = {"t": "state", "s": s, "msg": msg[:120], "icon": icon}
        self._send(self._last_state)

    def text(self, role: str, msg: str) -> None:
        self._send({"t": "text", "role": role, "msg": msg[:400]})

    def level(self, v: float) -> None:
        now = time.monotonic()
        if now - self._last_level >= 0.06:  # ~15 aggiornamenti al secondo
            self._last_level = now
            self._send({"t": "level", "v": int(max(0, min(100, v)))})

    def _heartbeat(self) -> None:
        # Ogni 3 s: ora e carico del PC per la barra in alto. Senza notizie dal
        # PC per 8 s il display mostra "In attesa del PC".
        psutil.cpu_percent()
        while True:
            time.sleep(3)
            self._send({"t": "ping", "time": time.strftime("%H:%M"),
                        "cpu": round(psutil.cpu_percent()), "ram": round(psutil.virtual_memory().percent)})

    def port_present(self) -> bool:
        """La porta della scheda c'è ancora (la scheda è attaccata), anche se non è aperta."""
        port = self.port or (self._wanted if self._wanted not in ("auto", "off") else None)
        return bool(port) and port in {p.device for p in list_ports.comports()}

    def _linked(self, on: bool) -> None:
        if self._on_link:
            try:
                self._on_link(on)
            except Exception:
                log.exception("Errore avvisando del collegamento della scheda")

    def _send(self, msg: dict) -> None:
        with self._lock:
            if not self._ser:
                return
            try:
                self._ser.write((json.dumps(msg, ensure_ascii=False) + "\n").encode())
                return
            except serial.SerialException:
                log.warning("ESP32 scollegato")
                self._close()
        self._linked(False)

    def _close(self) -> None:
        try:
            if self._ser:
                self._ser.close()
        finally:
            self._ser = None

    def _open(self) -> bool:
        port = find_port() if self._wanted == "auto" else self._wanted
        if not port:
            return False
        try:
            ser = serial.Serial()
            ser.port, ser.baudrate, ser.timeout = port, 115200, 0.2
            # Con DTR/RTS bassi l'apertura della porta non resetta l'ESP32.
            ser.dtr = ser.rts = False
            ser.open()
        except serial.SerialException as e:
            log.debug("Porta %s non disponibile: %s", port, e)
            return False
        with self._lock:
            self._ser = ser
        self.port = port
        log.info("ESP32 collegato su %s", port)
        self._linked(True)
        if self._last_state:
            self._send(self._last_state)
        return True

    def _run(self) -> None:
        buf = b""
        while True:
            if not self._ser and not self._open():
                time.sleep(2)
                continue
            try:
                buf += self._ser.read(256)
            except (serial.SerialException, AttributeError, TypeError):
                with self._lock:
                    was_open = self._ser is not None  # se no l'ha già chiusa _send
                    self._close()
                if was_open:
                    log.warning("ESP32 scollegato")
                    self._linked(False)
                continue
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                line = line.strip()
                if not line.startswith(b"{"):
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get("t") == "hello":
                    log.info("Display pronto (%s %s)", event.get("fw"), event.get("ver", ""))
                    if self._last_state:
                        self._send(self._last_state)
                    continue
                try:  # un errore nella gestione di un evento non deve fermare la lettura
                    self._on_event(event)
                except Exception:
                    log.exception("Errore gestendo l'evento %s", event)
