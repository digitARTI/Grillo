# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""The user's side of the system task \Grillo\Aggiorna (the all-users install: Program Files is not writable).

request() puts the files in the user's own folder of the inbox, %PROGRAMDATA%\Grillo\arrivo\<SID>\, and the request
in arrivo\<SID>.json, with a new random id; it starts the task with schtasks (any user who has signed in may run it,
nobody but the administrators may change it) and waits for stato\esiti\<SID>.json with that id: the task writes it,
users can only read it. Then it removes its own files: the task never deletes anything in the inbox. What the task
does is in apply_pending.py. Standard library only (pywin32 for the SID of the user, on Windows).

Going back to the previous version is not a request: only an administrator does it (decided by the user, 2026-12-13),
with rollback_elevated(), which runs installa_passi --torna-indietro through the UAC prompt.

Outcomes ("esito"): applicato, voce_installata; occupato (a Grillo of this install is open for
another user), niente (no previous version), rifiutato and non_applicato (with "messaggio"), errore. Two more come
from here and never from the task: errore when the task cannot be started, and tempo_scaduto when it does not answer
in time. After tempo_scaduto the request stays in the inbox and the task may still serve it later (its outcome then
waits in stato\esiti); the next request of the same user replaces it.
"""

import json
import logging
import os
import shutil
import stat
import subprocess
import sys
import time
import uuid
from pathlib import Path

from . import install_mode
from .i18n import _

log = logging.getLogger("grillo.system_task")

TASK = r"\Grillo\Aggiorna"
OUTCOMES = "esiti"
POLL = 0.25


def user_sid() -> str:
    """The SID of this process's user, from its token."""
    import win32api
    import win32security

    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32security.TOKEN_QUERY)
    return win32security.ConvertSidToStringSid(win32security.GetTokenInformation(token, win32security.TokenUser)[0])


def _owner_sid(path: Path) -> str | None:
    if sys.platform != "win32":
        return None
    import win32security

    sd = win32security.GetFileSecurity(str(path), win32security.OWNER_SECURITY_INFORMATION)
    return win32security.ConvertSidToStringSid(sd.GetSecurityDescriptorOwner())


def _own_folder(folder: Path, sid: str) -> None:
    """arrivo\\<SID>, real and this user's, emptied of its plain files. OSError if someone else made it, or made it
    a link: writing or deleting through it would touch a folder chosen by someone else."""
    try:
        st = os.lstat(folder)
    except FileNotFoundError:
        folder.mkdir()
        return
    if not stat.S_ISDIR(st.st_mode) or stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
        raise OSError(f"{folder} is not a real folder")
    owner = _owner_sid(folder)
    if owner is not None and owner != sid:
        raise OSError(f"{folder} belongs to someone else")
    with os.scandir(folder) as it:
        entries = list(it)
    for entry in entries:
        if entry.is_file(follow_symlinks=False):
            os.unlink(entry.path)


def _outcome(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _clean(inbox: Path, sid: str) -> None:
    try:
        (inbox / f"{sid}.json").unlink(missing_ok=True)
        _own_folder(inbox / sid, sid)
    except OSError as e:
        log.warning("Inbox not cleaned: %s", e)


def request(action: dict, files: list[Path], timeout: float = 120.0, root: Path | None = None) -> dict:
    """Asks the task for action ({"azione": ...}, see apply_pending.py) with these files, and waits for the outcome:
    a dict with "esito" (see above). It never raises."""
    inbox, state = install_mode.inbox_dir(), install_mode.state_dir(root)
    request_id = str(uuid.uuid4())
    try:
        sid = user_sid()
        _own_folder(inbox / sid, sid)
        for f in files:
            shutil.copyfile(f, inbox / sid / f.name)
        tmp = inbox / f"{sid}.json.tmp"  # not a request name: the task ignores it
        tmp.write_text(json.dumps({**action, "id": request_id}), encoding="utf-8")
        os.replace(tmp, inbox / f"{sid}.json")  # last: the files are already there
    except Exception as e:
        log.warning("Inbox not written: %s", e)
        return {"esito": "errore", "messaggio": type(e).__name__}
    try:
        r = subprocess.run(["schtasks", "/run", "/tn", TASK], capture_output=True, text=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("Task not started: %s", e)
        _clean(inbox, sid)
        return {"esito": "errore", "messaggio": type(e).__name__}
    if r.returncode != 0:
        log.warning("schtasks /run: %s %s", r.returncode, (r.stderr or r.stdout or "").strip())
        _clean(inbox, sid)
        return {"esito": "errore", "messaggio": (r.stderr or r.stdout or "").strip()}
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        data = _outcome(state / OUTCOMES / f"{sid}.json")
        if data and data.get("id") == request_id:
            _clean(inbox, sid)
            return data
        time.sleep(POLL)
    log.warning("The task did not answer in %.0f seconds", timeout)
    return {"esito": "tempo_scaduto"}


def rollback_elevated(root: Path, wait: float = 300.0) -> str:
    """Runs python -I -m grillo.installa_passi --torna-indietro --folder ROOT as an administrator (ShellExecuteEx
    "runas": Windows asks, and decides who may). "ok", "niente" (no previous version), "annullato" (the prompt was
    cancelled or refused) or "errore"."""
    import ctypes
    from ctypes import wintypes

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]

    python = root / "python" / "python.exe"
    info = SHELLEXECUTEINFOW(cbSize=ctypes.sizeof(SHELLEXECUTEINFOW), fMask=0x00000040 | 0x00000400,  # NOCLOSEPROCESS, NO_UI
                             lpVerb="runas", lpFile=str(python if python.is_file() else Path(sys.executable)),
                             lpParameters=f'-I -m grillo.installa_passi --torna-indietro --folder "{root}"',
                             lpDirectory=str(root), nShow=0)
    shell32, k32 = ctypes.WinDLL("shell32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        error = ctypes.get_last_error()
        log.warning("Elevated rollback not started: %s", error)
        return "annullato" if error == 1223 else "errore"  # ERROR_CANCELLED: the prompt was cancelled
    try:
        k32.WaitForSingleObject(info.hProcess, int(wait * 1000))
        code = wintypes.DWORD()
        k32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
    finally:
        k32.CloseHandle(info.hProcess)
    return {0: "ok", 1: "niente"}.get(code.value, "errore")


def text(outcome: dict) -> str:
    """What to say for an outcome that is not a success."""
    kind = outcome.get("esito")
    if kind == "occupato":
        return _("Grillo is open for another user of this PC: I cannot change it now. Try again when it is closed there.")
    if kind == "tempo_scaduto":
        return _("The Grillo update task did not answer. Try again later.")
    if kind in ("rifiutato", "niente", "non_applicato") and outcome.get("messaggio"):
        return _(str(outcome["messaggio"]))  # the task writes English: here it becomes the user's language
    return _("The Grillo update task could not be started. Try again later.")
