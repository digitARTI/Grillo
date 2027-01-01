# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Learned labels (phase D): the name the user, or the vision model, gives to an element that has none.

Many icon-only buttons have no name for UI Automation, and the reader would just say
"button". With Grillo+E the user types what it is called; with Grillo+Shift+E the vision
model proposes it by looking at the element's crop. From then on the reader says it with that name.

An element is recognized by program, type and AutomationId; if the AutomationId is missing, by class and
position in the window (in steps of 8 pixels: it survives small shifts, not a redraw of the
window). The labels are in labels.json next to the user's settings.
"""

import ctypes
import json
import logging
import os
import sys
import threading
from ctypes import wintypes
from pathlib import Path

from . import settings
from .app_modules import programs

log = logging.getLogger("grillo.labels")
WINDOWS = sys.platform == "win32"
user32 = ctypes.WinDLL("user32", use_last_error=True) if WINDOWS else None  # on macOS: not there, not called
STEP = 8  # pixels: the position is rounded to this step

def program(pid: int) -> str:
    """The name of a process's executable (msedge.exe, outlook.exe...), in lowercase: with ".exe", because
    it is in the signature of the labels already saved."""
    return programs.executable(pid)


def window_origin(window: int | None = None) -> tuple[int, int] | None:
    """The top left corner of the window (the one in front if not given), or None if it has no frame: on the Mac
    asked to the app with the bounded question, so an app that does not answer does not stall the reader."""
    if WINDOWS:
        r = wintypes.RECT()
        user32.GetWindowRect(window or user32.GetForegroundWindow(), ctypes.byref(r))
        return r.left, r.top
    from .mac import events  # only here: Windows never imports the Mac side

    return events.window_origin(window)


def signature(d: dict, window: int | None = None, origin: tuple[int, int] | None = None) -> str | None:
    """How the element is recognized next time. None if it cannot be (the process is missing, or the window has no
    frame). origin: the window's top left corner, when already known (a whole window read asks it once)."""
    pid = d.get("pid")
    if not pid:
        return None
    base = f"{program(int(pid))}|{d.get('tipo')}"
    if d.get("id_auto"):
        return f"{base}|id={d['id_auto']}"
    rect = d.get("rect") or ()
    if len(rect) != 4:
        return None
    if origin is None:
        origin = d.get("origine_finestra")  # put on the card by who read the whole window
    if origin is None:
        origin = window_origin(window)
    if not origin:
        return None
    left, top = origin
    sx, sy, w, h = rect
    return f"{base}|{d.get('classe') or ''}|{(sx - left) // STEP},{(sy - top) // STEP},{w // STEP},{h // STEP}"


class Labels:
    def __init__(self, f: Path | None = None):
        self._f = f
        self._lock = threading.Lock()
        self.voices: dict[str, str] = {}
        self.load()

    def file(self) -> Path | None:
        if self._f is not None:
            return self._f
        user = settings.SETTINGS.user_file
        return user.parent / "labels.json" if user else None

    def load(self) -> None:
        f = self.file()
        voices = {}
        if f is not None:
            try:
                data = json.loads(f.read_text(encoding="utf-8-sig"))
                voices = {str(k): str(v) for k, v in data.items() if str(v).strip()} if isinstance(data, dict) else {}
            except FileNotFoundError:
                pass
            except (OSError, ValueError) as e:
                log.warning("Labels unreadable (%s): ignoring them", e)
        with self._lock:
            self.voices = voices

    def _save(self) -> None:
        f = self.file()
        if f is None:
            raise RuntimeError("No user file: the labels cannot be saved")
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps(self.voices, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, f)

    def name(self, d: dict, window: int | None = None, origin: tuple[int, int] | None = None) -> str:
        """The element's label, or an empty string. Costs almost nothing if there are none."""
        if not self.voices:
            return ""
        try:
            key = signature(d, window, origin)
        except Exception:
            return ""
        return self.voices.get(key, "") if key else ""

    def set(self, d: dict, name: str) -> bool:
        """Saves (or, with an empty name, removes) the element's label. False if it is not recognized."""
        key = signature(d)
        if not key:
            return False
        with self._lock:
            if name.strip():
                self.voices[key] = " ".join(name.split())
            else:
                self.voices.pop(key, None)
            self._save()
        log.info("Label %s: %s", "saved" if name.strip() else "removed",
                 "|".join(key.split("|")[:2]))  # not the rest: a web page chooses its identifiers
        return True


LABELS = Labels()
