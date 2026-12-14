# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Programs, volume, lock and shutdown on macOS, for the assistant's tools (tools.py)."""

import logging
import subprocess
from pathlib import Path

import AppKit

log = logging.getLogger("grillo.mac")

# The common names, in Italian and in English, of the apps of the system -> the name of their bundle.
ALIAS = {
    "calcolatrice": "Calculator", "calculator": "Calculator", "blocco note": "TextEdit", "notepad": "TextEdit",
    "textedit": "TextEdit", "esplora risorse": "Finder", "esplora file": "Finder", "file explorer": "Finder",
    "explorer": "Finder", "file": "Finder", "files": "Finder", "finder": "Finder", "terminale": "Terminal",
    "terminal": "Terminal", "prompt dei comandi": "Terminal", "command prompt": "Terminal",
    "gestione attività": "Activity Monitor", "task manager": "Activity Monitor",
    "monitoraggio attività": "Activity Monitor", "impostazioni": "System Settings", "settings": "System Settings",
    "impostazioni di sistema": "System Settings", "pannello di controllo": "System Settings",
    "control panel": "System Settings", "strumento di cattura": "Screenshot", "snipping tool": "Screenshot",
    "edge": "Microsoft Edge", "word": "Microsoft Word", "excel": "Microsoft Excel",
    "powerpoint": "Microsoft PowerPoint", "outlook": "Microsoft Outlook", "teams": "Microsoft Teams",
    "chrome": "Google Chrome", "posta": "Mail", "calendario": "Calendar", "note": "Notes", "musica": "Music",
}
FOLDERS = {"download": "Downloads", "downloads": "Downloads", "documenti": "Documents", "documents": "Documents",
           "desktop": "Desktop", "scrivania": "Desktop", "immagini": "Pictures", "pictures": "Pictures",
           "musica": "Music", "music": "Music", "video": "Movies", "videos": "Movies", "filmati": "Movies"}
APP_FOLDERS = [Path("/Applications"), Path("/System/Applications"), Path("/System/Applications/Utilities"),
               Path("/Applications/Utilities"), Path.home() / "Applications"]


def _apps() -> list[tuple[str, Path]]:
    """The installed apps: (the name the user sees, in the language of the Mac; path)."""
    fm = AppKit.NSFileManager.defaultManager()
    found = []
    for folder in APP_FOLDERS:
        try:
            for p in folder.iterdir():
                if p.suffix == ".app":
                    found.append((str(fm.displayNameAtPath_(str(p))).removesuffix(".app"), p))
                    found.append((p.stem, p))
        except OSError:
            continue
    return found


def find_app(name: str) -> Path | None:
    """An app by its name (Italian or English): the same name first, then the shortest that contains it."""
    key = ALIAS.get(name.strip().lower(), name.strip()).lower()
    best = None
    for shown, path in _apps():
        low = shown.lower()
        if low == key:
            return path
        if key in low and (best is None or len(low) < len(best[0])):
            best = (low, path)
    return best[1] if best else None


def open_path(path: Path | str, app: Path | None = None) -> None:
    """Opens a file, a folder or an app as a double click in the Finder: the app comes to the front."""
    subprocess.run(["open", "-a", str(app), str(path)] if app else ["open", str(path)], check=True, timeout=15,
                   capture_output=True)


def running(name: str) -> list:
    """The running apps with that name (the one shown, the bundle's or an alias), Grillo excluded."""
    key = name.strip().lower()
    wanted = {key, ALIAS.get(key, key).lower()}
    from .ax import regular_apps

    me = AppKit.NSRunningApplication.currentApplication().processIdentifier()
    found = []
    for a in regular_apps():
        # Without the direction marks some apps put in their name (WhatsApp starts with one).
        names = {str(a.localizedName() or "").strip("\u200e\u200f\u202a\u202b\u202c").lower()}
        url = a.bundleURL()
        if url is not None:
            names.add(Path(str(url.path())).stem.lower())
        if names & wanted and a.processIdentifier() != me:
            found.append(a)
    return found


def quit_app(a) -> bool:
    """Quits an app as Cmd+Q: if there are changes to save, the app asks."""
    return bool(a.terminate())


def osascript(script: str) -> str:
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=15)
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or f"osascript exited with {r.returncode}")
    return r.stdout.strip()


def set_volume(level: int) -> None:
    osascript(f"set volume output volume {max(0, min(100, level))} without output muted")


def toggle_mute() -> None:
    osascript("set volume output muted not (output muted of (get volume settings))")


def lock() -> None:
    """Locks the Mac: Ctrl+Cmd+Q, the shortcut of the system."""
    from . import keyboard

    keyboard.combo(["ctrl", "cmd", "q"])


def shutdown(action: str) -> bool:
    """spegni, riavvia, sospendi. The first two ask System Events (macOS asks once for the permission to control
    it); the apps with unsaved changes ask to save, as with the Apple menu."""
    if action == "sospendi":
        subprocess.Popen(["pmset", "sleepnow"])
        return True
    verb = {"spegni": "shut down", "riavvia": "restart"}.get(action)
    if not verb:
        return False
    osascript(f'tell application "System Events" to {verb}')
    return True


def find_files(text: str, roots: list[Path], limit: int = 15) -> list[str]:
    """Files whose name contains text, with Spotlight (mdfind): in a moment even in big folders."""
    found = []
    for root in roots:
        if not root.exists():
            continue
        try:
            r = subprocess.run(["mdfind", "-onlyin", str(root), "-name", text], capture_output=True, text=True,
                               timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            continue
        found += [line for line in r.stdout.splitlines() if line and text.lower() in Path(line).name.lower()]
        if len(found) >= limit:
            break
    return found[:limit]
