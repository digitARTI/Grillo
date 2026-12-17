# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""USB serial connection with the ESP32 (Grillo's display).

Protocol: one JSON line per message, 115200 baud. Lines that are not
JSON (ESP32 log) are ignored.

PC -> ESP32
  {"t":"state","s":"idle|listening|thinking|speaking|confirm|error","msg":"...","icon":"..."}
                                   icon: mic speaker check (green), dots gear question (yellow),
                                   alert cross (red); msg is visible only in the confirmation
  {"t":"text","role":"user|grillo","msg":"..."}
  {"t":"level","v":0-100}          microphone or voice level, to animate the sphere
  {"t":"ping","time":"HH:MM","cpu":12,"ram":45,"lang":"en|it"}   every 3 s;
                                   lang is Grillo's language, for the display's own texts: the board
                                   remembers it. Firmware up to 0.3 ignores it

ESP32 -> PC
  {"t":"hello","fw":"grillo","ver":"..."}
  {"t":"talk","s":"down|up"}       hold to speak
  {"t":"confirm","v":true|false}   confirm or cancel a risky action
  {"t":"cancel"}                   interrupts the answer in progress
"""

import ctypes
import json
import logging
import threading
import time
from typing import Callable

import psutil
import serial
from serial.tools import list_ports

from . import i18n

log = logging.getLogger("grillo.device")

# Typical USB-serial chips of ESP32 boards: CH340, CP210x, CH9102, FTDI.
_USB_IDS = {(0x1A86, 0x7523), (0x1A86, 0x55D4), (0x10C4, 0xEA60), (0x0403, 0x6001)}
HELLO = b'"fw":"grillo"'  # in the greeting the firmware sends every 2 s while the PC is silent


def candidate_ports() -> list[str]:
    """The COM ports with a USB-serial chip of an ESP32 board (not necessarily Grillo's)."""
    return sorted(p.device for p in list_ports.comports() if (p.vid, p.pid) in _USB_IDS)


def find_port() -> str | None:
    ports = candidate_ports()
    return ports[0] if ports else None


def usb_problems() -> list[int]:
    """The USB-serial boards plugged in, each with its Windows problem code:
    0 if it works, 28 if the driver is missing (then no COM port appears). Only on Windows: elsewhere []."""
    import sys

    if sys.platform != "win32":
        return []
    import winreg

    cfgmgr = ctypes.WinDLL("cfgmgr32")
    found = []
    for vid, pid in _USB_IDS:
        name = f"VID_{vid:04X}&PID_{pid:04X}"
        try:
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Enum\USB\{name}")
        except OSError:
            continue  # never plugged into this PC
        with key:
            for i in range(64):
                try:
                    instance = winreg.EnumKey(key, i)
                except OSError:
                    break
                node, status, problem = ctypes.c_uint32(), ctypes.c_ulong(), ctypes.c_ulong()
                # Without the flag it finds only the devices plugged in right now.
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
        self._on_link = on_link  # True when the board connects, False when it disconnects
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
        if now - self._last_level >= 0.06:  # ~15 updates per second
            self._last_level = now
            self._send({"t": "level", "v": int(max(0, min(100, v)))})

    def _heartbeat(self) -> None:
        # Every 3 s: time and PC load for the top bar, and the language of the display's texts.
        # With no news from the PC for 8 s the display goes back to waiting for the PC.
        psutil.cpu_percent()
        while True:
            time.sleep(3)
            self._send({"t": "ping", "time": time.strftime("%H:%M"),
                        "cpu": round(psutil.cpu_percent()), "ram": round(psutil.virtual_memory().percent),
                        "lang": i18n.current_language()})

    def port_present(self) -> bool:
        """The board's port is still there (the board is plugged in), even if it is not open."""
        port = self.port or (self._wanted if self._wanted not in ("auto", "off") else None)
        return bool(port) and port in {p.device for p in list_ports.comports()}

    def _linked(self, on: bool) -> None:
        if self._on_link:
            try:
                self._on_link(on)
            except Exception:
                log.exception("Error notifying about the board connection")

    def _send(self, msg: dict) -> None:
        with self._lock:
            if not self._ser:
                return
            try:
                self._ser.write((json.dumps(msg, ensure_ascii=False) + "\n").encode())
                return
            except serial.SerialException:
                log.warning("ESP32 unplugged")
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
            # With DTR/RTS low, opening the port does not reset the ESP32.
            ser.dtr = ser.rts = False
            ser.open()
        except serial.SerialException as e:
            log.debug("Port %s not available: %s", port, e)
            return False
        with self._lock:
            self._ser = ser
        self.port = port
        log.info("ESP32 connected on %s", port)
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
                    was_open = self._ser is not None  # otherwise _send has already closed it
                    self._close()
                if was_open:
                    log.warning("ESP32 unplugged")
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
                    log.info("Display ready (%s %s)", event.get("fw"), event.get("ver", ""))
                    if self._last_state:
                        self._send(self._last_state)
                    continue
                try:  # an error in handling an event must not stop the reading
                    self._on_event(event)
                except Exception:
                    log.exception("Error handling event %s", event)
