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

from . import impostazioni

log = logging.getLogger("grillo.etichette")
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenProcess.restype = ctypes.c_void_p
kernel32.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
PASSO = 8  # pixel: la posizione si arrotonda a questo passo

_programmi: dict[int, str] = {}


def programma(pid: int) -> str:
    """Il nome dell'eseguibile di un processo (msedge.exe, outlook.exe...), in minuscolo."""
    if pid in _programmi:
        return _programmi[pid]
    nome = ""
    h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if h:
        buf = ctypes.create_unicode_buffer(1024)
        n = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            nome = Path(buf.value).name.lower()
        kernel32.CloseHandle(h)
    _programmi[pid] = nome
    return nome


def firma(d: dict, finestra: int | None = None) -> str | None:
    """Come si riconosce l'elemento la prossima volta. None se non si può (manca il processo)."""
    pid = d.get("pid")
    if not pid:
        return None
    base = f"{programma(int(pid))}|{d.get('tipo')}"
    if d.get("id_auto"):
        return f"{base}|id={d['id_auto']}"
    rect = d.get("rect") or ()
    if len(rect) != 4:
        return None
    r = wintypes.RECT()
    user32.GetWindowRect(finestra or user32.GetForegroundWindow(), ctypes.byref(r))
    sx, sy, w, h = rect
    return f"{base}|{d.get('classe') or ''}|{(sx - r.left) // PASSO},{(sy - r.top) // PASSO},{w // PASSO},{h // PASSO}"


class Etichette:
    def __init__(self, f: Path | None = None):
        self._f = f
        self._lock = threading.Lock()
        self.voci: dict[str, str] = {}
        self.carica()

    def file(self) -> Path | None:
        if self._f is not None:
            return self._f
        utente = impostazioni.IMPOSTAZIONI.file_utente
        return utente.parent / "etichette.json" if utente else None

    def carica(self) -> None:
        f = self.file()
        voci = {}
        if f is not None:
            try:
                dati = json.loads(f.read_text(encoding="utf-8-sig"))
                voci = {str(k): str(v) for k, v in dati.items() if str(v).strip()} if isinstance(dati, dict) else {}
            except FileNotFoundError:
                pass
            except (OSError, ValueError) as e:
                log.warning("Etichette illeggibili (%s): le ignoro", e)
        with self._lock:
            self.voci = voci

    def _salva(self) -> None:
        f = self.file()
        if f is None:
            raise RuntimeError("Nessun file dell'utente: le etichette non si possono salvare")
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps(self.voci, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, f)

    def nome(self, d: dict) -> str:
        """L'etichetta dell'elemento, o una stringa vuota. Costa quasi niente se non ce ne sono."""
        if not self.voci:
            return ""
        try:
            chiave = firma(d)
        except Exception:
            return ""
        return self.voci.get(chiave, "") if chiave else ""

    def imposta(self, d: dict, nome: str) -> bool:
        """Salva (o, con un nome vuoto, toglie) l'etichetta dell'elemento. False se non si riconosce."""
        chiave = firma(d)
        if not chiave:
            return False
        with self._lock:
            if nome.strip():
                self.voci[chiave] = " ".join(nome.split())
            else:
                self.voci.pop(chiave, None)
            self._salva()
        log.info("Etichetta %s: %s", "salvata" if nome.strip() else "tolta", chiave)
        return True


ETICHETTE = Etichette()
