# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Etichette imparate (fase D): il nome che l'utente, o la vista, dà a un elemento che non ne ha.

Tanti pulsanti fatti di sola icona non hanno un nome per UI Automation, e il lettore direbbe solo
«pulsante». Con Grillo+E l'utente scrive come si chiama; con Grillo+Maiuscolo+E lo propone la
vista guardando il ritaglio dell'elemento. Da lì in poi il lettore lo dice con quel nome.

Un elemento si riconosce da programma, tipo e AutomationId; se l'AutomationId manca, da classe e
posizione nella finestra (a passi di 8 pixel: regge piccoli spostamenti, non un ridisegno della
finestra). Le etichette stanno in etichette.json accanto alle impostazioni dell'utente.
"""

import ctypes
import json
import logging
import os
import threading
from ctypes import wintypes
from pathlib import Path

from . import settings
from .app_modules import programs

log = logging.getLogger("grillo.labels")
user32 = ctypes.WinDLL("user32", use_last_error=True)
STEP = 8  # pixel: la posizione si arrotonda a questo passo

def program(pid: int) -> str:
    """Il nome dell'eseguibile di un processo (msedge.exe, outlook.exe...), in minuscolo: con «.exe», perché
    sta nella firma delle etichette già salvate."""
    return programs.executable(pid)


def signature(d: dict, window: int | None = None) -> str | None:
    """Come si riconosce l'elemento la prossima volta. None se non si può (manca il processo)."""
    pid = d.get("pid")
    if not pid:
        return None
    base = f"{program(int(pid))}|{d.get('tipo')}"
    if d.get("id_auto"):
        return f"{base}|id={d['id_auto']}"
    rect = d.get("rect") or ()
    if len(rect) != 4:
        return None
    r = wintypes.RECT()
    user32.GetWindowRect(window or user32.GetForegroundWindow(), ctypes.byref(r))
    sx, sy, w, h = rect
    return f"{base}|{d.get('classe') or ''}|{(sx - r.left) // STEP},{(sy - r.top) // STEP},{w // STEP},{h // STEP}"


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
        return user.parent / "etichette.json" if user else None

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
                log.warning("Etichette illeggibili (%s): le ignoro", e)
        with self._lock:
            self.voices = voices

    def _save(self) -> None:
        f = self.file()
        if f is None:
            raise RuntimeError("Nessun file dell'utente: le etichette non si possono salvare")
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps(self.voices, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, f)

    def name(self, d: dict) -> str:
        """L'etichetta dell'elemento, o una stringa vuota. Costa quasi niente se non ce ne sono."""
        if not self.voices:
            return ""
        try:
            key = signature(d)
        except Exception:
            return ""
        return self.voices.get(key, "") if key else ""

    def set(self, d: dict, name: str) -> bool:
        """Salva (o, con un nome vuoto, toglie) l'etichetta dell'elemento. False se non si riconosce."""
        key = signature(d)
        if not key:
            return False
        with self._lock:
            if name.strip():
                self.voices[key] = " ".join(name.split())
            else:
                self.voices.pop(key, None)
            self._save()
        log.info("Etichetta %s: %s", "salvata" if name.strip() else "tolta", key)
        return True


LABELS = Labels()
