# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The process that prepares the file of «Report a problem»: python -m grillo.report_run, started by the supervisor
(reporting.py), never by the core. It asks the application everything the reader never could (an application that does
not answer holds only this process), and it writes in the user's folders without uiAccess.

On stdin a line of JSON, {"mode": "photo" | "record", "hwnd": int, "element": {...}, "processes": [...]}. The line "stop",
or stdin closed (Grillo is closing), ends it at once with what there is. On stdout a single line of JSON:
{"ok": bool, "where": "desktop" | "documents" | "grillo", "name": str, "clipboard": bool, "texts": bool}; when ok is
false only "error", the kind of error.
"""

import ctypes
import json
import os
import re
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from . import diagnosis, report

PHOTO_TIME = 20.0  # seconds for the questions to the window
RECORD_TIME = 310.0  # the supervisor stops it at 300 (reporting.py): this is for a supervisor that does not
CLIPBOARD_TRIES, CLIPBOARD_WAIT = 5, 0.2
_LONGEST = 1_000_000  # bytes of the request

# What of the reader's element goes in the file (events.PROPERTIES): the texts only as their length.
_TEXTS = ("nome", "valore", "aiuto")
_NUMBERS = ("tipo", "hwnd", "pid", "abilitato", "password", "ha_valore", "sola_lettura", "ha_spunta", "spunta",
            "ha_espansione", "espansione", "ha_selezione", "selezionato", "ha_intervallo", "posizione", "quanti")
_NAMES = ("tipo_locale", "classe", "id_auto")
_MASKED = re.compile(r"<\d+ characters>")


def _request(line: bytes) -> dict:
    """The request, checked. ValueError if it is not one."""
    request = json.loads(line.decode("utf-8"))
    if not isinstance(request, dict) or request.get("mode") not in ("photo", "record"):
        raise ValueError("mode")
    if type(request.get("hwnd")) is not int or request["hwnd"] < 0:
        raise ValueError("hwnd")
    element, processes = request.get("element") or {}, request.get("processes") or []
    if not isinstance(request.get("element", {}), dict) or not isinstance(processes, list):
        raise ValueError("element")
    return {"mode": request["mode"], "hwnd": request["hwnd"], "element": element,
            "processes": [p for p in processes if isinstance(p, dict)]}


def _element(d: dict) -> str:
    """The element as the reader had it when the key was pressed."""
    lines = []
    for key in _TEXTS:
        if text := d.get(key):
            lines.append(f"{key}: {text if _MASKED.fullmatch(str(text)) else diagnosis.mask(text, False)}")
    lines += [f"{key}: {d[key]}" for key in _NUMBERS if isinstance(d.get(key), (int, float))]
    lines += [f"{key}: {d[key][:100]}" for key in _NAMES if isinstance(d.get(key), str) and d[key]]
    return "\n".join(lines) or "(none)"


class _Lines:
    """What the diagnosis writes, with the time, as in the logs: the threads write here, also after the end."""

    def __init__(self):
        self._lock = threading.Lock()
        self._lines: list[str] = []

    def __call__(self, line: str = "") -> None:
        now = time.time()
        with self._lock:
            self._lines.append(f"{time.strftime('%H:%M:%S', time.localtime(now))},{int(now * 1000) % 1000:03d}  {line}")

    def text(self) -> str:
        with self._lock:
            return "\n".join(self._lines)


def _photograph(request: dict, write: _Lines, stop: threading.Event) -> list[str]:
    """Returns the notes for the top of the file."""
    done = threading.Event()

    def ask() -> None:
        diagnosis.trial(write, "window", lambda: diagnosis.photograph(write, request["hwnd"]))
        done.set()

    threading.Thread(target=ask, name="window", daemon=True).start()
    end = time.monotonic() + PHOTO_TIME
    while not done.wait(0.05) and not stop.is_set() and time.monotonic() < end:
        pass
    if done.is_set():
        return []
    if stop.is_set():
        return ["Grillo was closing: the window was not read to the end"]
    return [f"The window did not answer within {PHOTO_TIME:g} s: what it gives is not complete"]


def _record(request: dict, write: _Lines, stop: threading.Event) -> list[str]:
    begin = time.monotonic()

    def record() -> None:
        diagnosis.Recorder(write, first=request["hwnd"]).run(stop, RECORD_TIME)

    diagnosis.trial(write, "recording", record)
    return [f"Recording of {time.monotonic() - begin:.0f} s"]


def prepare(request: dict, stop: threading.Event) -> dict:
    """Collects, writes the file and puts it in the clipboard. Returns the answer."""
    when, write, recording = datetime.now(), _Lines(), request["mode"] == "record"
    reader_log = report.log_folders()[0] / "reader.log"
    mark = report.log_mark(reader_log)
    notes = [f"{when:%Y-%m-%d %H:%M:%S}, {'recording' if recording else 'photograph'}",
             "The texts of the screen are not here, only their length. The keys pressed are not recorded."]
    notes += (_record if recording else _photograph)(request, write, stop)
    sections = [("Element with the focus, as the reader had it", _element(request["element"])),
                ("Events and windows" if recording else "Window", write.text())]
    if recording:
        sections.append(("During the recording: reader.log", report.log_since(reader_log, mark)))
    sections += report.state_sections(request["processes"])
    texts = report.texts_in_logs(sections)
    if texts:
        notes[1] = "THE LOGS HOLD TEXTS FROM THE SCREEN: read this file before you send it."
    path, where = report.save(report.compose([(title, report.clean(text)) for title, text in sections], notes), when)
    return {"ok": True, "where": where, "name": path.name, "clipboard": to_clipboard(path), "texts": texts}


# --- clipboard ----------------------------------------------------------------------------------------

def _open_clipboard() -> bool:
    return bool(ctypes.WinDLL("user32").OpenClipboard(None))


def to_clipboard(path: Path) -> bool:
    """The file itself (CF_HDROP), as the File Explorer copies it: Control+V attaches it to a chat. False if the
    clipboard stays taken by another program."""
    if sys.platform != "win32":
        return False
    from ctypes import wintypes

    for __ in range(CLIPBOARD_TRIES):
        if _open_clipboard():
            break
        time.sleep(CLIPBOARD_WAIT)
    else:
        return False
    user32, kernel32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GlobalAlloc.restype = kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalLock.argtypes = kernel32.GlobalUnlock.argtypes = kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    # DROPFILES: where the names start, a point that does not count, fWide = 1; then the names, each with its zero.
    data = b"".join(n.to_bytes(4, "little") for n in (20, 0, 0, 0, 1)) + f"{path}\0\0".encode("utf-16-le")
    try:
        memory = kernel32.GlobalAlloc(0x0042, len(data))  # GMEM_MOVEABLE | GMEM_ZEROINIT
        if not memory:
            return False
        ctypes.memmove(kernel32.GlobalLock(memory), data, len(data))
        kernel32.GlobalUnlock(memory)
        if user32.EmptyClipboard() and user32.SetClipboardData(15, memory):  # CF_HDROP: now it belongs to Windows
            return True
        kernel32.GlobalFree(memory)
        return False
    finally:
        user32.CloseClipboard()


# --- the process ----------------------------------------------------------------------------------------

def run(source, output) -> None:
    """Reads the request from source (bytes), writes the answer on output (text)."""
    stop = threading.Event()

    def listen() -> None:
        while (line := source.readline(_LONGEST)) and line.strip() != b"stop":
            pass
        stop.set()

    try:
        request = _request(source.readline(_LONGEST))
        threading.Thread(target=listen, name="stdin", daemon=True).start()
        answer = prepare(request, stop)
    except Exception as e:  # whoever pressed the key must hear that it did not work, whatever it is
        answer = {"ok": False, "error": diagnosis.error_text(e, False)}
    output.write(json.dumps(answer) + "\n")
    output.flush()


def main() -> None:
    output, sys.stdout = sys.stdout, sys.stderr  # only the answer goes there
    run(sys.stdin.buffer, output)
    os._exit(0)  # without waiting for a thread stuck on an application


if __name__ == "__main__":
    main()
