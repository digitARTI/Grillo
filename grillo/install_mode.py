# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Install mode: per user (the default) or for all users.

The all-users install carries a marker file in its folder; without it, everything stays in the
install folder, as always. Standard library only: the system task (apply_pending.py, as SYSTEM) imports it, and
importing grillo.settings would open a settings file.
"""

import os
from pathlib import Path

from . import secure_mode

ROOT = Path(__file__).resolve().parent.parent  # the same as settings.ROOT

MARKER = "all-users.json"


def all_users(root: Path | None = None) -> bool:
    return ((root or ROOT) / MARKER).exists()


def data_dir(root: Path | None = None) -> Path:
    """Where the user's data lives: the install folder, or %LOCALAPPDATA%\\Grillo (created if missing). The copy on
    the secure desktop (SYSTEM) has no profile of its own to use: %PROGRAMDATA%\\Grillo\\stato\\protetto, never created
    here (the system task makes it, protected)."""
    root = root or ROOT
    if secure_mode.ACTIVE:
        return state_dir(root) / "protetto"
    if not all_users(root):
        return root
    path = Path(os.environ["LOCALAPPDATA"]) / "Grillo"
    path.mkdir(parents=True, exist_ok=True)
    return path


def state_dir(root: Path | None = None) -> Path:
    """Where the update state lives: <root>/aggiornamenti, or %PROGRAMDATA%\\Grillo\\stato."""
    root = root or ROOT
    if not all_users(root):
        return root / "aggiornamenti"
    return Path(os.environ["PROGRAMDATA"]) / "Grillo" / "stato"


def inbox_dir() -> Path:
    """Where this user leaves his requests for the system task (all-users install): %LOCALAPPDATA%\\Grillo\\arrivo, in
    his own profile, where nobody else can write. The task reads it as him (apply_pending.impersonating), with the
    folder Windows gives for his token: so here too the known folder (SHGetKnownFolderPath), not the variable,
    which may say something else (then the task would never find the request). The variable only off Windows."""
    local = known_folder(FOLDERID_LOCAL_APP_DATA) or os.environ["LOCALAPPDATA"]
    return Path(local) / "Grillo" / "arrivo"


def known_folder(guid: str, token=None) -> Path | None:
    """A known folder as Windows knows it (SHGetKnownFolderPath), not as the environment says: of this process's
    user, or of the user of token (a handle: the system task asks for each user it reads). None off Windows."""
    if os.name != "nt":
        return None
    import ctypes
    import uuid
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                    ("Data4", ctypes.c_ubyte * 8)]

    u = uuid.UUID(guid)
    g = GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))
    shell32, ole32 = ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32")
    shell32.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(GUID), wintypes.DWORD, wintypes.HANDLE,
                                             ctypes.POINTER(ctypes.c_wchar_p)]
    path = ctypes.c_wchar_p()
    if shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, int(token) if token else None, ctypes.byref(path)) != 0:
        return None
    try:
        return Path(path.value)
    finally:
        ole32.CoTaskMemFree(path)


FOLDERID_PROGRAM_DATA = "62AB5D82-FDC1-4DC3-A9DD-070D1D495D97"
FOLDERID_LOCAL_APP_DATA = "F1B32785-6FBA-4FCF-9D55-7B8E7F157091"
