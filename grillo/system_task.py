# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""The user's side of the system task \Grillo\Aggiorna (the all-users install: Program Files is not writable).

request() puts the files and the request (richiesta.json, with a new random id) in the user's own inbox,
%LOCALAPPDATA%\Grillo\arrivo, in his profile, where nobody else can write; it starts the task with schtasks (any
user who has signed in may run it, nobody but the administrators may change it) and waits for
%PROGRAMDATA%\Grillo\stato\esiti\<SID>.<id>.json: the task writes it as a new file, only this user can read it. Then it
removes its own files: the task never deletes anything in an inbox. The task reads the inbox as this user, with the
folder Windows gives for his token, so a moved known folder works too. Two requests of the same session wait for
each other (the mutex Local\GrilloRichiesta): there is one richiesta.json. What the task does is in
apply_pending.py. Standard library only (pywin32 for the SID of the user, on Windows).

Going back to the previous version is not a request: only an administrator does it (decided by the user, 2026-12-13),
with rollback_elevated(), which runs installa_passi --go-back through the UAC prompt.

Outcomes ("esito"): applicato, voce_installata, impostazioni_copiate (the settings for the secure desktop,
secure_settings.request_copy); occupato (a Grillo of this install is open for
another user), rifiutato and non_applicato (with "messaggio"), errore, tempo_scaduto (the task could not read the
files in its time limit). From here too: errore when the task cannot be started, and tempo_scaduto when it does not
answer in time (or another request of this session does not end). After tempo_scaduto the request stays in the inbox and the task may still serve it later (its outcome then
waits in stato\esiti); the task deletes it when it answers the next request of the same user.
"""

import json
import logging
import os
import shutil
import stat
import subprocess
import sys
import time
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from . import install_mode
from .i18n import _

log = logging.getLogger("grillo.system_task")

TASK = r"\Grillo\Aggiorna"
OUTCOMES = "esiti"
REQUEST = "richiesta.json"
POLL = 0.25
RUN_AGAIN = 5.0  # seconds between two /run while waiting: one made while the task already runs is ignored (IgnoreNew)
MUTEX = "Local\\GrilloRichiesta"
_LOCK = threading.Lock()  # off Windows (the tests): the same, for this process


def user_sid() -> str:
    """The SID of this process's user, from its token."""
    import win32api
    import win32security

    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32security.TOKEN_QUERY)
    return win32security.ConvertSidToStringSid(win32security.GetTokenInformation(token, win32security.TokenUser)[0])


def _clear(inbox: Path) -> None:
    """Removes the plain files of this user's own inbox (never through a link: then nothing is removed)."""
    try:
        st = os.lstat(inbox)
    except FileNotFoundError:
        return
    if not stat.S_ISDIR(st.st_mode) or stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
        raise OSError(f"{inbox} is not a real folder")
    with os.scandir(inbox) as it:
        entries = list(it)
    for entry in entries:
        if entry.is_file(follow_symlinks=False):
            os.unlink(entry.path)


@contextmanager
def _one_at_a_time(timeout: float) -> Iterator[bool]:
    """The mutex of this session's requests (Local\\GrilloRichiesta), for at most timeout seconds: True if taken."""
    if sys.platform != "win32":
        got = _LOCK.acquire(timeout=timeout)
        try:
            yield got
        finally:
            if got:
                _LOCK.release()
        return
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = wintypes.HANDLE
    k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.ReleaseMutex.argtypes = k32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = k32.CreateMutexW(None, False, MUTEX)
    if not handle:
        yield True  # no mutex: better one more request than none
        return
    got = k32.WaitForSingleObject(handle, int(timeout * 1000)) in (0, 0x80)  # WAIT_OBJECT_0, WAIT_ABANDONED
    try:
        yield got
    finally:
        if got:
            k32.ReleaseMutex(handle)
        k32.CloseHandle(handle)


def _outcome(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _clean(inbox: Path) -> None:
    try:
        _clear(inbox)
    except OSError as e:
        log.warning("Inbox not cleaned: %s", e)


def _run_task(timeout: float = 30.0) -> str | None:
    """Starts the task: None if schtasks said yes (also when the task already runs, and nothing starts), or why not."""
    try:
        r = subprocess.run(["schtasks", "/run", "/tn", TASK], capture_output=True, text=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("Task not started: %s", e)
        return type(e).__name__
    if r.returncode != 0:
        why = (r.stderr or r.stdout or "").strip()
        log.warning("schtasks /run: %s %s", r.returncode, why)
        return why
    return None


def request(action: dict, files: list[Path], timeout: float = 120.0, root: Path | None = None) -> dict:
    """Asks the task for action ({"azione": ...}, see apply_pending.py) with these files, and waits for the outcome:
    a dict with "esito" (see above). It never raises."""
    with _one_at_a_time(timeout) as got:
        if not got:
            log.warning("Another request of this session did not end in %.0f seconds", timeout)
            return {"esito": "tempo_scaduto"}
        return _request(action, files, timeout, root)


def _request(action: dict, files: list[Path], timeout: float, root: Path | None) -> dict:
    inbox, state = install_mode.inbox_dir(), install_mode.state_dir(root)
    request_id = str(uuid.uuid4())
    try:
        sid = user_sid()
        _clear(inbox)
        inbox.mkdir(parents=True, exist_ok=True)
        for f in files:
            shutil.copyfile(f, inbox / f.name)
        tmp = inbox / (REQUEST + ".tmp")  # not the request name: the task ignores it
        tmp.write_text(json.dumps({**action, "id": request_id}), encoding="utf-8")
        os.replace(tmp, inbox / REQUEST)  # last: the files are already there
    except Exception as e:
        log.warning("Inbox not written: %s", e)
        return {"esito": "errore", "messaggio": type(e).__name__}
    error = _run_task()
    if error is not None:
        _clean(inbox)
        return {"esito": "errore", "messaggio": error}
    end, again = time.monotonic() + timeout, time.monotonic() + RUN_AGAIN
    while time.monotonic() < end:
        data = _outcome(state / OUTCOMES / f"{sid}.{request_id}.json")
        if data and data.get("id") == request_id:
            _clean(inbox)
            return data
        if time.monotonic() >= again:
            # A run that had already passed this inbox when the request came never sees it. Whoever is being served or
            # was served is safe: the running task makes this one ignored, and an id with its outcome is not served
            # again (apply_pending). A failure is only logged: the first run may still answer.
            _run_task(RUN_AGAIN)
            again = time.monotonic() + RUN_AGAIN
        time.sleep(POLL)
    log.warning("The task did not answer in %.0f seconds", timeout)
    return {"esito": "tempo_scaduto"}


def _runas(file: str, parameters: str, directory: str, wait: float) -> tuple[int, int | None]:
    """ShellExecuteEx "runas" (Windows asks, and decides who may), then waits for the process: (0, exit code), or
    (the Windows error, None) if it did not start."""
    import ctypes
    from ctypes import wintypes

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]

    info = SHELLEXECUTEINFOW(cbSize=ctypes.sizeof(SHELLEXECUTEINFOW), fMask=0x00000040 | 0x00000400,  # NOCLOSEPROCESS, NO_UI
                             lpVerb="runas", lpFile=file, lpParameters=parameters, lpDirectory=directory, nShow=0)
    shell32, k32 = ctypes.WinDLL("shell32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        return ctypes.get_last_error() or 1, None
    try:
        k32.WaitForSingleObject(info.hProcess, int(wait * 1000))
        code = wintypes.DWORD()
        k32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
    finally:
        k32.CloseHandle(info.hProcess)
    return 0, code.value


def rollback_elevated(root: Path, wait: float = 300.0) -> str:
    """Runs python -I -m grillo.installa_passi --go-back --folder ROOT as an administrator, through the UAC prompt.
    "ok", "niente" (no previous version), "occupato" (Grillo is open for another user), "annullato" (the prompt was
    cancelled or refused) or "errore"."""
    python = root / "python" / "python.exe"
    error, code = _runas(str(python if python.is_file() else Path(sys.executable)),
                         f'-I -m grillo.installa_passi --go-back --folder "{root}"', str(root), wait)
    if error:
        log.warning("Elevated rollback not started: %s", error)
        return "annullato" if error == 1223 else "errore"  # ERROR_CANCELLED: the prompt was cancelled
    return {0: "ok", 1: "niente", 4: "occupato"}.get(code, "errore")


def text(outcome: dict) -> str:
    """What to say for an outcome that is not a success."""
    kind = outcome.get("esito")
    if kind == "occupato":
        return _("Grillo is running for another user of this PC: I cannot change it now. Try again when it is closed "
                 "there.")
    if kind == "tempo_scaduto":
        return _("The Grillo update task did not answer. Try again later.")
    if kind in ("rifiutato", "niente", "non_applicato") and outcome.get("messaggio"):
        return _(str(outcome["messaggio"]))  # the task writes English: here it becomes the user's language
    return _("The Grillo update task could not be started. Try again later.")
